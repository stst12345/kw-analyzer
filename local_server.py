#!/usr/bin/env python3
"""🔍 키워드 황금비율 판독기 (kw.1yeol.com) — 로컬 D1(SQLite) 에뮬레이션 + API 서버.

Cloudflare Pages Functions(`functions/api/[[path]].js`)와 같은 엔드포인트·응답 계약을
로컬 SQLite에서 그대로 구현한다. 실제 네이버 API 왕복은 env 키가 있을 때 동작하며,
테스트에서는 FakeNaverClient를 주입한다.

실행:
    python3 local_server.py --port 8793 --fresh
    python3 local_server.py --db /tmp/kw-test.db --fresh
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import math
import mimetypes
import os
import pathlib
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
DEFAULT_DB = ROOT / "local.db"
DATA = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))

SITE_URL = DATA["site"]["url"].rstrip("/")
ADSENSE_CLIENT = DATA["adsense"]["client"]
ADSENSE_ENABLED = bool(DATA["adsense"]["enabled"])
ADSENSE_SLOTS = dict(DATA["adsense"]["slots"])

CACHE_DAYS = 7
RATE_WINDOW_SEC = 600
RATE_MAX = 30
SEARCHAD_DAILY_LIMIT = 800
BLOG_DAILY_LIMIT = 800
MAX_KEYWORD_LEN = 40
MIN_VOLUME_FOR_TOP_GRADE = 100
GRADE_MIN = {"S": 0.20, "A": 0.07, "B": 0.03, "C": 0.01}
GRADE_LABEL = {"S": "초틈새 블루오션", "A": "틈새 유망", "B": "경쟁 보통", "C": "경쟁 치열", "D": "포화"}
KST = timezone(timedelta(hours=9))

SEED_KEYWORDS = [
    {"keyword": "중도상환수수료계산기", "pc": 3670, "mobile": 7670, "total": 11340, "blogDocs": 41881, "ratio": 0.27077, "grade": "S"},
    {"keyword": "아이폰배터리교체비용", "pc": 1920, "mobile": 13700, "total": 15620, "blogDocs": 198968, "ratio": 0.07851, "grade": "A"},
    {"keyword": "뽀모도로", "pc": 1410, "mobile": 6220, "total": 7630, "blogDocs": 104980, "ratio": 0.07268, "grade": "A"},
    {"keyword": "청약가점계산기", "pc": 340, "mobile": 920, "total": 1260, "blogDocs": 31159, "ratio": 0.04044, "grade": "B"},
    {"keyword": "롯데리아메뉴추천", "pc": 890, "mobile": 3870, "total": 4760, "blogDocs": 324683, "ratio": 0.01466, "grade": "C"},
]


# ───────────────────────────── 순수 함수 (JS와 동일 계약) ─────────────────────────────

def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso(ms: int) -> str:
    dt = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def kst_day_key(ms: int) -> str:
    dt = datetime.fromtimestamp(ms / 1000, tz=timezone.utc) + timedelta(hours=9)
    return dt.strftime("%Y-%m-%d")


def client_key(ip: str) -> str:
    return "kw-analyzer:" + hashlib.sha256(ip.encode("utf-8")).hexdigest()[:16]


def normalize_keyword(raw) -> str:
    if not isinstance(raw, str):
        return ""
    s = raw
    for ch in ("\x00", "\x01", "\x02", "\x03", "\x04", "\x05", "\x06", "\x07", "\x08", "\x0b", "\x0c", "\x0e", "\x0f",
               "\x10", "\x11", "\x12", "\x13", "\x14", "\x15", "\x16", "\x17", "\x18", "\x19", "\x1a", "\x1b", "\x1c",
               "\x1d", "\x1e", "\x1f", "\x7f"):
        s = s.replace(ch, " ")
    for ch in (",", "\t", "\r", "\n"):
        s = s.replace(ch, " ")
    s = " ".join(s.split())
    if not s:
        return ""
    if len(s) > MAX_KEYWORD_LEN:
        return ""
    return s


def searchad_keyword(keyword) -> str:
    return "".join(str(keyword or "").split())


def parse_count(v) -> int:
    if isinstance(v, bool):
        return 0
    if isinstance(v, (int, float)):
        return max(0, int(round(v))) if v == v else 0
    s = str(v if v is not None else "").replace(",", "").strip()
    if not s:
        return 0
    if s.startswith("<"):
        return 5
    try:
        return max(0, int(round(float(s))))
    except ValueError:
        return 0


def round_ratio(n: float) -> float:
    # JS Math.round와 동일한 반올림(양수 half-up)
    return math.floor((n or 0) * 100000 + 0.5) / 100000


def compute_ratio(total, blog_docs) -> float:
    t = max(0, float(total or 0))
    d = max(0, float(blog_docs or 0))
    if d > 0:
        return round_ratio(t / d)
    return 9.99999 if t > 0 else 0.0


def grade_for(ratio, total) -> str:
    r = float(ratio or 0)
    t = float(total or 0)
    g = "D"
    if r >= GRADE_MIN["S"]:
        g = "S"
    elif r >= GRADE_MIN["A"]:
        g = "A"
    elif r >= GRADE_MIN["B"]:
        g = "B"
    elif r >= GRADE_MIN["C"]:
        g = "C"
    if t < MIN_VOLUME_FOR_TOP_GRADE and g in ("S", "A"):
        g = "B"
    return g


def pick_keyword_row(keyword, keyword_list):
    target = searchad_keyword(keyword).lower()
    for row in keyword_list or []:
        if isinstance(row, dict) and isinstance(row.get("relKeyword"), str) and searchad_keyword(row["relKeyword"]).lower() == target:
            return row
    return None


def build_related(keyword, keyword_list, limit: int = 10):
    target = searchad_keyword(keyword).lower()
    seen = set()
    out = []
    for row in keyword_list or []:
        if not isinstance(row, dict) or not isinstance(row.get("relKeyword"), str):
            continue
        rk = row["relKeyword"].strip()
        if not rk:
            continue
        key = rk.lower()
        if key == target or key in seen:
            continue
        seen.add(key)
        pc = parse_count(row.get("monthlyPcQcCnt"))
        mobile = parse_count(row.get("monthlyMobileQcCnt"))
        out.append({
            "keyword": rk, "pc": pc, "mobile": mobile, "total": pc + mobile,
            "compIdx": row.get("compIdx") if isinstance(row.get("compIdx"), str) else "",
        })
    out.sort(key=lambda r: (-r["total"], -r["pc"], r["keyword"]))
    return out[:limit]


def round1(n) -> float:
    try:
        return math.floor(float(n or 0) * 10 + 0.5) / 10
    except (TypeError, ValueError):
        return 0.0


def build_result(keyword, keyword_row, blog_docs, now_ms: int) -> dict:
    row = keyword_row or {}
    pc = parse_count(row.get("monthlyPcQcCnt"))
    mobile = parse_count(row.get("monthlyMobileQcCnt"))
    total = pc + mobile
    docs = max(0, int(round(float(blog_docs or 0))))
    ratio = compute_ratio(total, docs)
    grade = grade_for(ratio, total)
    return {
        "keyword": keyword,
        "pc": pc,
        "mobile": mobile,
        "total": total,
        "blogDocs": docs,
        "ratio": ratio,
        "grade": grade,
        "gradeLabel": GRADE_LABEL[grade],
        "compIdx": row.get("compIdx") if isinstance(row.get("compIdx"), str) else "",
        "avgPcClicks": round1(row.get("monthlyAvePcClkCnt")),
        "avgMobileClicks": round1(row.get("monthlyAveMobileClkCnt")),
        "matched": keyword_row is not None,
        "fetchedAt": utc_iso(now_ms),
    }


def build_trending(lookup_rows, seed_list=None) -> dict:
    seeds = SEED_KEYWORDS if seed_list is None else seed_list
    rows = []
    for r in lookup_rows or []:
        total = max(0, int(r.get("total") or 0))
        ratio = float(r.get("ratio") or 0)
        rows.append({
            "keyword": str(r.get("keyword") or ""),
            "lookups": max(0, int(r.get("lookups") or 0)),
            "pc": max(0, int(r.get("pc") or 0)),
            "mobile": max(0, int(r.get("mobile") or 0)),
            "total": total,
            "blogDocs": max(0, int(r.get("blogDocs") or 0)),
            "ratio": ratio,
            "grade": r.get("grade") or grade_for(ratio, total),
            "source": "lookup",
        })
    niche = sorted(
        [r for r in rows if r["total"] >= MIN_VOLUME_FOR_TOP_GRADE],
        key=lambda r: (-r["ratio"], -r["lookups"], r["keyword"]),
    )[:5]
    if len(niche) < 5:
        have = {r["keyword"].lower() for r in niche}
        for s in seeds or []:
            if len(niche) >= 5:
                break
            k = str(s.get("keyword") or "")
            if not k or k.lower() in have:
                continue
            have.add(k.lower())
            niche.append({
                "keyword": k,
                "lookups": 0,
                "pc": int(s.get("pc") or 0),
                "mobile": int(s.get("mobile") or 0),
                "total": int(s.get("total") or 0),
                "blogDocs": int(s.get("blogDocs") or 0),
                "ratio": float(s.get("ratio") or 0),
                "grade": s.get("grade") or grade_for(float(s.get("ratio") or 0), int(s.get("total") or 0)),
                "source": "seed",
            })
    popular = sorted(rows, key=lambda r: (-r["lookups"], -r["ratio"], r["keyword"]))[:5]
    return {"niche": niche, "popular": popular}


# ───────────────────────────── 네이버 API 클라이언트 ─────────────────────────────

class NaverError(Exception):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


class NaverClient:
    """네이버 검색광고 키워드도구 + 네이버 블로그 검색 API."""

    def __init__(self, access_key=None, secret_key=None, customer_id=None,
                 client_id=None, client_secret=None, fetch=None, now_ms=None):
        self.access_key = access_key if access_key is not None else os.environ.get("NAVER_SEARCH_ACCESS_LICENSE_KEY", "")
        self.secret_key = secret_key if secret_key is not None else os.environ.get("NAVER_SEARCH_SECRET_KEY", "")
        self.customer_id = customer_id if customer_id is not None else os.environ.get("NAVER_SEARCH_CUSTOMER_ID", "")
        self.client_id = client_id if client_id is not None else os.environ.get("NAVER_CLIENT_ID", "")
        self.client_secret = client_secret if client_secret is not None else os.environ.get("NAVER_CLIENT_SECRET", "")
        self._fetch = fetch
        self._now_ms = now_ms

    def configured(self) -> bool:
        return all([self.access_key, self.secret_key, self.customer_id, self.client_id, self.client_secret])

    def _now(self) -> int:
        return int(self._now_ms()) if callable(self._now_ms) else int(time.time() * 1000)

    def _get(self, url: str, headers: dict) -> dict:
        if self._fetch is not None:
            return self._fetch(url, headers)
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise NaverError(f"http_{e.code}", e.code)
        except Exception as e:  # noqa: BLE001
            raise NaverError(str(e), 0)

    def signature(self, timestamp: str, method: str, path: str) -> str:
        message = f"{timestamp}.{method}.{path}".encode("utf-8")
        digest = hmac.new(self.secret_key.encode("utf-8"), message, hashlib.sha256).digest()
        return base64.b64encode(digest).decode("ascii")

    def keyword_tool(self, keyword: str):
        if not (self.access_key and self.secret_key and self.customer_id):
            raise NaverError("not_configured")
        ts = str(self._now())
        qs = urllib.parse.urlencode({"hintKeywords": searchad_keyword(keyword), "showDetail": "1"})
        url = "https://api.searchad.naver.com/keywordstool?" + qs
        data = self._get(url, {
            "X-Timestamp": ts,
            "X-API-KEY": self.access_key,
            "X-Customer": self.customer_id,
            "X-Signature": self.signature(ts, "GET", "/keywordstool"),
        })
        kl = data.get("keywordList") if isinstance(data, dict) else None
        return kl if isinstance(kl, list) else []

    def blog_total(self, keyword: str) -> int:
        if not (self.client_id and self.client_secret):
            raise NaverError("not_configured")
        qs = urllib.parse.urlencode({"query": keyword, "display": 1})
        url = "https://openapi.naver.com/v1/search/blog.json?" + qs
        data = self._get(url, {
            "X-Naver-Client-Id": self.client_id,
            "X-Naver-Client-Secret": self.client_secret,
        })
        try:
            total = int(data.get("total"))
        except (TypeError, ValueError, AttributeError):
            total = 0
        return max(0, total)


# ───────────────────────────── DB ─────────────────────────────

def init_db(db_path: pathlib.Path, fresh: bool = True) -> None:
    if fresh and db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


def reset_baseline(db_path: pathlib.Path) -> None:
    conn = sqlite3.connect(db_path)
    try:
        for t in ("kw_cache", "kw_lookups", "rate_events", "api_usage"):
            conn.execute(f"DELETE FROM {t}")
        conn.commit()
    finally:
        conn.close()


# ───────────────────────────── HTTP 서버 ─────────────────────────────

DEFAULT_LIMITS = {
    "cache_days": CACHE_DAYS,
    "rate_window_sec": RATE_WINDOW_SEC,
    "rate_max": RATE_MAX,
    "searchad_daily_limit": SEARCHAD_DAILY_LIMIT,
    "blog_daily_limit": BLOG_DAILY_LIMIT,
}


class KwAnalyzerServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, addr, db_path: pathlib.Path, adsense_enabled: bool = True,
                 runtime: str = "local-sqlite", fail_mode: str | None = None, quiet: bool = True,
                 now_ms: int | None = None, naver: NaverClient | None = None, limits: dict | None = None):
        self.db_path = db_path
        self.adsense_enabled = adsense_enabled
        self.runtime = runtime
        self.fail_mode = fail_mode  # None | 'analyze' | 'trending' | 'health' | 'all'
        self.quiet = quiet
        self.now_ms = now_ms
        self.naver = naver if naver is not None else NaverClient()
        self.limits = dict(DEFAULT_LIMITS)
        if limits:
            self.limits.update(limits)
        super().__init__(addr, Handler)


class Handler(SimpleHTTPRequestHandler):
    server: KwAnalyzerServer

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PUBLIC), **kwargs)

    def log_message(self, fmt, *args):
        if not getattr(self.server, "quiet", True):
            super().log_message(fmt, *args)

    def _now_ms(self) -> int:
        if self.server.now_ms is not None:
            return int(self.server.now_ms)
        return int(time.time() * 1000)

    def _send_json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.server.db_path, timeout=15)

    def _fail(self, mode: str) -> bool:
        fm = self.server.fail_mode
        return fm == "all" or fm == mode

    def _path(self) -> str:
        return urllib.parse.urlsplit(self.path).path

    def do_GET(self):
        path = self._path()
        if path.startswith("/api/"):
            self._api_get(path[len("/api/"):].strip("/"), urllib.parse.urlsplit(self.path).query)
            return
        self._serve_static(path)

    def do_HEAD(self):
        path = self._path()
        if path.startswith("/api/"):
            self._api_get(path[len("/api/"):].strip("/"), urllib.parse.urlsplit(self.path).query, head=True)
            return
        self._serve_static(path, head=True)

    def do_POST(self):
        path = self._path()
        if path.startswith("/api/"):
            name = path[len("/api/"):].strip("/")
            if name in ("health", "config", "analyze", "trending"):
                self._send_json({"ok": False, "error": "method_not_allowed"}, 405)
            else:
                self._send_json({"ok": False, "error": "not_found"}, 404)
            return
        self._send_json({"ok": False, "error": "not_found"}, 404)

    def _client_ip(self) -> str:
        hdr = self.headers.get("CF-Connecting-IP") or ""
        if not hdr:
            xff = self.headers.get("X-Forwarded-For") or ""
            hdr = xff.split(",")[0].strip() if xff else ""
        return hdr or self.client_address[0] or "unknown"

    def _api_get(self, name: str, query: str = "", head: bool = False):
        if name == "health":
            try:
                if self._fail("health"):
                    raise sqlite3.OperationalError("simulated")
                conn = self._db()
                try:
                    conn.execute("SELECT 1").fetchone()
                finally:
                    conn.close()
                self._send_json({"ok": True, "db": "ok", "runtime": self.server.runtime})
            except Exception:
                self._send_json({"ok": True, "db": "error", "runtime": self.server.runtime})
            return
        if name == "config":
            l = self.server.limits
            self._send_json({
                "ok": True,
                "siteUrl": SITE_URL,
                "adsense": {
                    "enabled": self.server.adsense_enabled,
                    "client": ADSENSE_CLIENT,
                    "slots": ADSENSE_SLOTS,
                },
                "limits": {
                    "cacheDays": l["cache_days"],
                    "rateWindowSec": l["rate_window_sec"],
                    "rateMax": l["rate_max"],
                    "searchadDailyLimit": l["searchad_daily_limit"],
                    "blogDailyLimit": l["blog_daily_limit"],
                    "maxKeywordLen": MAX_KEYWORD_LEN,
                },
            })
            return
        if name == "analyze":
            self._api_analyze(query)
            return
        if name == "trending":
            self._api_trending()
            return
        self._send_json({"ok": False, "error": "not_found"}, 404)

    def _api_trending(self):
        try:
            if self._fail("trending"):
                raise sqlite3.OperationalError("simulated")
            conn = self._db()
            try:
                cols = ["keyword", "lookups", "total_volume", "pc", "mobile", "blog_docs", "ratio", "grade"]
                rows = conn.execute(
                    "SELECT " + ", ".join(cols) + " FROM kw_lookups"
                ).fetchall()
            finally:
                conn.close()
            lookup_rows = [
                {"keyword": r[0], "lookups": r[1], "total": r[2], "pc": r[3], "mobile": r[4],
                 "blogDocs": r[5], "ratio": r[6], "grade": r[7]}
                for r in rows
            ]
            board = build_trending(lookup_rows, SEED_KEYWORDS)
            self._send_json({
                "ok": True,
                "day": kst_day_key(self._now_ms()),
                "niche": board["niche"],
                "popular": board["popular"],
                "keywordCount": len(lookup_rows),
            })
        except Exception:
            self._send_json({"ok": False, "error": "server_error"}, 500)

    def _api_analyze(self, query: str):
        try:
            params = urllib.parse.parse_qs(query, keep_blank_values=True)
            raw = (params.get("keyword") or [""])[0]
            keyword = normalize_keyword(raw)
            if not keyword:
                self._send_json({"ok": False, "error": "invalid_keyword",
                                 "message": f"키워드는 1~{MAX_KEYWORD_LEN}자로 입력해 주세요."}, 400)
                return
            if self._fail("analyze"):
                raise sqlite3.OperationalError("simulated")
            now_ms = self._now_ms()
            limits = self.server.limits
            conn = self._db()
            try:
                ck = client_key(self._client_ip())
                window_start = now_ms - limits["rate_window_sec"] * 1000
                used = conn.execute(
                    "SELECT COUNT(*) FROM rate_events WHERE client_key = ? AND created_at >= ?",
                    (ck, window_start),
                ).fetchone()[0]
                if used >= limits["rate_max"]:
                    oldest = conn.execute(
                        "SELECT MIN(created_at) FROM rate_events WHERE client_key = ? AND created_at >= ?",
                        (ck, window_start),
                    ).fetchone()[0]
                    base = int(oldest or window_start)
                    retry = max(1, int((base + limits["rate_window_sec"] * 1000 - now_ms + 999) // 1000))
                    conn.close()
                    conn = None
                    self._send_json({
                        "ok": False, "error": "rate_limited",
                        "message": f"짧은 시간에 너무 많이 조회했어요. {max(1, (retry + 59) // 60)}분 뒤에 다시 시도해 주세요.",
                        "retryAfterSec": retry,
                    }, 429)
                    return
                conn.execute("INSERT INTO rate_events (client_key, created_at) VALUES (?, ?)", (ck, now_ms))
                conn.execute("DELETE FROM rate_events WHERE created_at < ?", (now_ms - 24 * 3600 * 1000,))
                conn.commit()

                cache_key = keyword.lower()
                row = conn.execute(
                    "SELECT payload, expires_at FROM kw_cache WHERE cache_key = ? AND expires_at > ?",
                    (cache_key, now_ms),
                ).fetchone()
                if row is not None:
                    parsed = None
                    try:
                        parsed = json.loads(row[0])
                    except Exception:
                        parsed = None
                    if isinstance(parsed, dict) and isinstance(parsed.get("result"), dict):
                        result = parsed["result"]
                        self._record_lookup(conn, cache_key, result, now_ms)
                        conn.commit()
                        self._send_json({
                            "ok": True,
                            "cached": True,
                            "cacheUntil": utc_iso(int(row[1])),
                            "result": result,
                            "related": parsed.get("related") or [],
                        })
                        return

                day = kst_day_key(now_ms)
                usage = {r[0]: int(r[1] or 0) for r in conn.execute(
                    "SELECT source, calls FROM api_usage WHERE day = ?", (day,)).fetchall()}
                if usage.get("searchad", 0) >= limits["searchad_daily_limit"] or usage.get("blog", 0) >= limits["blog_daily_limit"]:
                    conn.close()
                    conn = None
                    self._send_json({"ok": False, "error": "daily_limit",
                                     "message": "오늘의 무료 API 조회 한도에 도달했어요. 내일 다시 시도해 주세요."}, 503)
                    return
                naver = self.server.naver
                if not naver.configured():
                    conn.close()
                    conn = None
                    self._send_json({"ok": False, "error": "not_configured",
                                     "message": "검색 API 설정이 준비되지 않았어요."}, 503)
                    return
                try:
                    keyword_list = naver.keyword_tool(keyword)
                    blog_total = naver.blog_total(keyword)
                except NaverError as e:
                    conn.close()
                    conn = None
                    self._send_json({"ok": False, "error": "upstream_error",
                                     "message": "검색 데이터를 불러오지 못했어요. 잠시 후 다시 시도해 주세요."}, 502)
                    return

                krow = pick_keyword_row(keyword, keyword_list)
                result = build_result(keyword, krow, blog_total, now_ms)
                related = build_related(keyword, keyword_list, 10)
                expires_at = now_ms + limits["cache_days"] * 24 * 3600 * 1000
                conn.execute(
                    "INSERT OR REPLACE INTO kw_cache (cache_key, keyword, payload, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                    (cache_key, keyword, json.dumps({"result": result, "related": related}, ensure_ascii=False), now_ms, expires_at),
                )
                for source in ("searchad", "blog"):
                    conn.execute(
                        "INSERT INTO api_usage (day, source, calls) VALUES (?, ?, 1) "
                        "ON CONFLICT(day, source) DO UPDATE SET calls = calls + 1",
                        (day, source),
                    )
                self._record_lookup(conn, cache_key, result, now_ms)
                conn.execute("DELETE FROM kw_cache WHERE expires_at < ?", (now_ms,))
                conn.execute("DELETE FROM api_usage WHERE day < ?", (kst_day_key(now_ms - 14 * 86400000),))
                conn.commit()
            finally:
                if conn is not None:
                    conn.close()
            self._send_json({
                "ok": True,
                "cached": False,
                "cacheUntil": utc_iso(expires_at),
                "result": result,
                "related": related,
            })
        except Exception:
            self._send_json({"ok": False, "error": "server_error",
                             "message": "일시적인 오류가 발생했어요. 잠시 후 다시 시도해 주세요."}, 500)

    @staticmethod
    def _record_lookup(conn: sqlite3.Connection, cache_key: str, result: dict, now_ms: int) -> None:
        conn.execute(
            """INSERT INTO kw_lookups (keyword, lookups, total_volume, pc, mobile, blog_docs, ratio, grade, first_seen_at, last_seen_at)
               VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(keyword) DO UPDATE SET
                 lookups = kw_lookups.lookups + 1,
                 total_volume = excluded.total_volume,
                 pc = excluded.pc,
                 mobile = excluded.mobile,
                 blog_docs = excluded.blog_docs,
                 ratio = excluded.ratio,
                 grade = excluded.grade,
                 last_seen_at = excluded.last_seen_at""",
            (cache_key, result.get("total", 0), result.get("pc", 0), result.get("mobile", 0),
             result.get("blogDocs", 0), result.get("ratio", 0), result.get("grade", "D"), now_ms, now_ms),
        )

    # ── 정적 파일 ──
    def _serve_static(self, path: str, head: bool = False):
        rel = path.lstrip("/")
        if rel == "":
            rel = "index.html"
        candidates = [rel]
        if rel.endswith("/"):
            candidates = [rel + "index.html"]
        elif "." not in pathlib.Path(rel).name:
            candidates.append(rel + ".html")
            candidates.append(rel + "/index.html")
        target = None
        for cand in candidates:
            p = (PUBLIC / cand).resolve()
            if PUBLIC.resolve() in p.parents and p.is_file():
                target = p
                break
        if target is None:
            not_found = PUBLIC / "404.html"
            if not_found.is_file():
                data = not_found.read_bytes()
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if not head:
                    self.wfile.write(data)
                return
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            if not head:
                self.wfile.write(b"404 Not Found")
            return
        data = target.read_bytes()
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json", "application/xml"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if not head:
            self.wfile.write(data)


def create_server(port: int = 0, db_path: pathlib.Path | str | None = None, fresh: bool = True,
                  adsense_enabled: bool = True, runtime: str = "local-sqlite",
                  fail_mode: str | None = None, now_ms: int | None = None,
                  naver: NaverClient | None = None, limits: dict | None = None) -> KwAnalyzerServer:
    db = pathlib.Path(db_path) if db_path else DEFAULT_DB
    if fresh and db.exists():
        db.unlink()
    init_db(db, fresh=fresh)
    return KwAnalyzerServer(("127.0.0.1", port), db, adsense_enabled=adsense_enabled,
                            runtime=runtime, fail_mode=fail_mode, now_ms=now_ms,
                            naver=naver, limits=limits)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8793)
    ap.add_argument("--db", type=str, default=str(DEFAULT_DB))
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--no-ads", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    srv = create_server(port=args.port, db_path=args.db, fresh=args.fresh, adsense_enabled=not args.no_ads)
    srv.quiet = not args.verbose
    print(f"kw-analyzer local server: http://127.0.0.1:{srv.server_address[1]}  db={args.db}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
