// 🔍 키워드 황금비율 판독기 (kw.1yeol.com) — Cloudflare Pages Functions API (D1)
// 라우트: /api/*  (functions/api/[[path]].js)
//  · GET  /api/health   — D1 연결 확인
//  · GET  /api/config   — 사이트·애드센스 슬롯·한도 설정 (비밀값 없음)
//  · GET  /api/analyze?keyword=… — 네이버 검색광고 키워드도구 + 네이버 블로그 검색 API 실조회
//        (7일 D1 캐시 · IP 해시당 10분 30회 제한 · 일일 외부 API 호출 상한 가드)
//  · GET  /api/trending — 오늘의 틈새 키워드 TOP 5 / 인기 조회 TOP 5 (D1 누적 기록 + 추천 씨앗)
// 저장 원칙: IP 원문 대신 'kw-analyzer:' + SHA-256 16자 해시만 24시간 이내 단기 보관.
// 비밀 키는 Cloudflare Pages Secrets(env)로만 두며 응답·로그·정적 파일에 넣지 않는다.

export const SITE_URL = 'https://kw.1yeol.com';
export const ADSENSE_CLIENT = 'ca-pub-3132562341790872';
export const ADSENSE_ENABLED = true;
export const ADSENSE_SLOTS = { top: '5036630134', mid: '6371085075', bottom: '7167969452' };

export const CACHE_DAYS = 7;
export const RATE_WINDOW_SEC = 600;
export const RATE_MAX = 30;
export const SEARCHAD_DAILY_LIMIT = 800;
export const BLOG_DAILY_LIMIT = 800;
export const MAX_KEYWORD_LEN = 40;
export const MIN_VOLUME_FOR_TOP_GRADE = 100;

export const GRADE_MIN = { S: 0.20, A: 0.07, B: 0.03, C: 0.01 };
export const GRADE_LABEL = { S: '초틈새 블루오션', A: '틈새 유망', B: '경쟁 보통', C: '경쟁 치열', D: '포화' };

// "오늘의 틈새 키워드 TOP 5" 기록이 5개 미만일 때 채우는 추천 씨앗 키워드
// (2026-12-21 네이버 검색광고 키워드도구 + 네이버 블로그 검색 API 실측값)
export const SEED_KEYWORDS = [
  { keyword: '중도상환수수료계산기', pc: 3670, mobile: 7670, total: 11340, blogDocs: 41881, ratio: 0.27077, grade: 'S' },
  { keyword: '아이폰배터리교체비용', pc: 1920, mobile: 13700, total: 15620, blogDocs: 198968, ratio: 0.07851, grade: 'A' },
  { keyword: '뽀모도로', pc: 1410, mobile: 6220, total: 7630, blogDocs: 104980, ratio: 0.07268, grade: 'A' },
  { keyword: '청약가점계산기', pc: 340, mobile: 920, total: 1260, blogDocs: 31159, ratio: 0.04044, grade: 'B' },
  { keyword: '롯데리아메뉴추천', pc: 890, mobile: 3870, total: 4760, blogDocs: 324683, ratio: 0.01466, grade: 'C' },
];

const JSON_HEADERS = {
  'Content-Type': 'application/json; charset=utf-8',
  'Cache-Control': 'no-store',
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
};

export function json(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: JSON_HEADERS });
}

// 한국 시간(UTC+9) 기준 'YYYY-MM-DD'
export function kstDayKey(ms) {
  return new Date(ms + 9 * 3600 * 1000).toISOString().slice(0, 10);
}

// ───────────────────────── 키워드 정규화·계산 (순수 함수) ─────────────────────────

export function normalizeKeyword(raw) {
  if (typeof raw !== 'string') return '';
  let s = raw
    .replace(/[\u0000-\u001f\u007f]/g, ' ')
    .replace(/[,\t\r\n]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  if (!s) return '';
  if (s.length > MAX_KEYWORD_LEN) return '';
  return s;
}

// 네이버 키워드도구는 hintKeywords에 공백이 들어가면 400(11001)을 돌려준다 → 공백 제거
export function searchadKeyword(keyword) {
  return String(keyword == null ? '' : keyword).replace(/\s+/g, '');
}

// 키워드도구 검색량: 정수 또는 '< 10' 문자열 → 보수적으로 5회 추정
export function parseCount(v) {
  if (typeof v === 'number') return Number.isFinite(v) ? Math.max(0, Math.round(v)) : 0;
  const s = String(v == null ? '' : v).replace(/,/g, '').trim();
  if (!s) return 0;
  if (s.startsWith('<')) return 5;
  const n = Number(s);
  return Number.isFinite(n) ? Math.max(0, Math.round(n)) : 0;
}

export function roundRatio(n) {
  return Math.round((Number(n) || 0) * 100000) / 100000;
}

export function computeRatio(total, blogDocs) {
  const t = Math.max(0, Number(total) || 0);
  const d = Math.max(0, Number(blogDocs) || 0);
  if (d > 0) return roundRatio(t / d);
  return t > 0 ? 9.99999 : 0;
}

// 포화도 등급: 황금비율(검색량÷문서수) 기준. 월검색량 100회 미만은 최대 B.
export function gradeFor(ratio, total) {
  const r = Number(ratio) || 0;
  const t = Number(total) || 0;
  let g = 'D';
  if (r >= GRADE_MIN.S) g = 'S';
  else if (r >= GRADE_MIN.A) g = 'A';
  else if (r >= GRADE_MIN.B) g = 'B';
  else if (r >= GRADE_MIN.C) g = 'C';
  if (t < MIN_VOLUME_FOR_TOP_GRADE && (g === 'S' || g === 'A')) g = 'B';
  return g;
}

export function pickKeywordRow(keyword, keywordList) {
  const target = searchadKeyword(keyword).toLowerCase();
  const list = Array.isArray(keywordList) ? keywordList : [];
  for (const row of list) {
    if (row && typeof row.relKeyword === 'string' && searchadKeyword(row.relKeyword).toLowerCase() === target) return row;
  }
  return null;
}

export function buildRelated(keyword, keywordList, limit = 10) {
  const target = searchadKeyword(keyword).toLowerCase();
  const list = Array.isArray(keywordList) ? keywordList : [];
  const seen = new Set();
  const out = [];
  for (const row of list) {
    if (!row || typeof row.relKeyword !== 'string') continue;
    const rk = row.relKeyword.trim();
    if (!rk) continue;
    const key = rk.toLowerCase();
    if (key === target || seen.has(key)) continue;
    seen.add(key);
    const pc = parseCount(row.monthlyPcQcCnt);
    const mobile = parseCount(row.monthlyMobileQcCnt);
    out.push({ keyword: rk, pc, mobile, total: pc + mobile, compIdx: typeof row.compIdx === 'string' ? row.compIdx : '' });
  }
  out.sort((a, b) => b.total - a.total || b.pc - a.pc || a.keyword.localeCompare(b.keyword));
  return out.slice(0, limit);
}

function round1(n) {
  return Math.round((Number(n) || 0) * 10) / 10;
}

export function buildResult(keyword, keywordRow, blogDocs, nowMs) {
  const row = keywordRow || {};
  const pc = parseCount(row.monthlyPcQcCnt);
  const mobile = parseCount(row.monthlyMobileQcCnt);
  const total = pc + mobile;
  const docs = Math.max(0, Math.round(Number(blogDocs) || 0));
  const ratio = computeRatio(total, docs);
  const grade = gradeFor(ratio, total);
  return {
    keyword,
    pc,
    mobile,
    total,
    blogDocs: docs,
    ratio,
    grade,
    gradeLabel: GRADE_LABEL[grade],
    compIdx: typeof row.compIdx === 'string' ? row.compIdx : '',
    avgPcClicks: round1(row.monthlyAvePcClkCnt),
    avgMobileClicks: round1(row.monthlyAveMobileClkCnt),
    matched: Boolean(keywordRow),
    fetchedAt: new Date(nowMs == null ? Date.now() : nowMs).toISOString(),
  };
}

export function buildTrending(lookupRows, seedList = SEED_KEYWORDS) {
  const rows = (Array.isArray(lookupRows) ? lookupRows : []).map((r) => {
    const total = Math.max(0, Number(r.total) || 0);
    const ratio = Number(r.ratio) || 0;
    return {
      keyword: String(r.keyword || ''),
      lookups: Math.max(0, Number(r.lookups) || 0),
      pc: Math.max(0, Number(r.pc) || 0),
      mobile: Math.max(0, Number(r.mobile) || 0),
      total,
      blogDocs: Math.max(0, Number(r.blogDocs) || 0),
      ratio,
      grade: r.grade || gradeFor(ratio, total),
      source: 'lookup',
    };
  });
  const niche = rows
    .filter((r) => r.total >= MIN_VOLUME_FOR_TOP_GRADE)
    .sort((a, b) => b.ratio - a.ratio || b.lookups - a.lookups || a.keyword.localeCompare(b.keyword))
    .slice(0, 5);
  if (niche.length < 5) {
    const have = new Set(niche.map((r) => r.keyword.toLowerCase()));
    for (const s of seedList || []) {
      if (niche.length >= 5) break;
      const k = String(s.keyword || '');
      if (!k || have.has(k.toLowerCase())) continue;
      have.add(k.toLowerCase());
      niche.push({
        keyword: k,
        lookups: 0,
        pc: Number(s.pc) || 0,
        mobile: Number(s.mobile) || 0,
        total: Number(s.total) || 0,
        blogDocs: Number(s.blogDocs) || 0,
        ratio: Number(s.ratio) || 0,
        grade: s.grade || gradeFor(Number(s.ratio) || 0, Number(s.total) || 0),
        source: 'seed',
      });
    }
  }
  const popular = rows
    .slice()
    .sort((a, b) => b.lookups - a.lookups || b.ratio - a.ratio || a.keyword.localeCompare(b.keyword))
    .slice(0, 5);
  return { niche, popular };
}

// ───────────────────────── 암호화·네이버 API ─────────────────────────

const B64_CHARS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';

export function bytesToBase64(bytes) {
  let out = '';
  for (let i = 0; i < bytes.length; i += 3) {
    const b0 = bytes[i];
    const b1 = i + 1 < bytes.length ? bytes[i + 1] : 0;
    const b2 = i + 2 < bytes.length ? bytes[i + 2] : 0;
    out += B64_CHARS[b0 >> 2];
    out += B64_CHARS[((b0 & 3) << 4) | (b1 >> 4)];
    out += i + 1 < bytes.length ? B64_CHARS[((b1 & 15) << 2) | (b2 >> 6)] : '=';
    out += i + 2 < bytes.length ? B64_CHARS[b2 & 63] : '=';
  }
  return out;
}

export async function sha256Hex(text) {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, '0')).join('');
}

export async function hmacSha256Base64(secret, message) {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const sig = await crypto.subtle.sign('HMAC', key, enc.encode(message));
  return bytesToBase64(new Uint8Array(sig));
}

export async function naverKeywordTool(env, keyword, fetchImpl = fetch, nowMs = Date.now()) {
  const k = searchadKeyword(keyword);
  const ts = String(nowMs);
  const signature = await hmacSha256Base64(env.NAVER_SEARCH_SECRET_KEY, `${ts}.GET./keywordstool`);
  const url = `https://api.searchad.naver.com/keywordstool?hintKeywords=${encodeURIComponent(k)}&showDetail=1`;
  const res = await fetchImpl(url, {
    headers: {
      'X-Timestamp': ts,
      'X-API-KEY': env.NAVER_SEARCH_ACCESS_LICENSE_KEY,
      'X-Customer': env.NAVER_SEARCH_CUSTOMER_ID,
      'X-Signature': signature,
    },
  });
  if (!res.ok) {
    const err = new Error('searchad_http_' + res.status);
    err.code = 'upstream_error';
    throw err;
  }
  const data = await res.json();
  return Array.isArray(data && data.keywordList) ? data.keywordList : [];
}

export async function naverBlogTotal(env, keyword, fetchImpl = fetch) {
  const url = `https://openapi.naver.com/v1/search/blog.json?query=${encodeURIComponent(keyword)}&display=1`;
  const res = await fetchImpl(url, {
    headers: {
      'X-Naver-Client-Id': env.NAVER_CLIENT_ID,
      'X-Naver-Client-Secret': env.NAVER_CLIENT_SECRET,
    },
  });
  if (!res.ok) {
    const err = new Error('blog_http_' + res.status);
    err.code = 'upstream_error';
    throw err;
  }
  const data = await res.json();
  const total = Number(data && data.total);
  return Number.isFinite(total) && total >= 0 ? Math.round(total) : 0;
}

function envInt(env, name, fallback) {
  const n = Number(env && env[name]);
  return Number.isFinite(n) && n > 0 ? Math.floor(n) : fallback;
}

export function getLimits(env) {
  const cacheDays = envInt(env, 'CACHE_DAYS', CACHE_DAYS);
  const rateWindowSec = envInt(env, 'RATE_WINDOW_SEC', RATE_WINDOW_SEC);
  const rateMax = envInt(env, 'RATE_MAX', RATE_MAX);
  return {
    cacheDays,
    cacheTtlMs: cacheDays * 24 * 3600 * 1000,
    rateWindowSec,
    rateWindowMs: rateWindowSec * 1000,
    rateMax,
    searchadDailyLimit: envInt(env, 'SEARCHAD_DAILY_LIMIT', SEARCHAD_DAILY_LIMIT),
    blogDailyLimit: envInt(env, 'BLOG_DAILY_LIMIT', BLOG_DAILY_LIMIT),
  };
}

// ───────────────────────── D1 기록 ─────────────────────────

async function recordLookup(db, cacheKey, result, nowMs) {
  await db
    .prepare(
      `INSERT INTO kw_lookups (keyword, lookups, total_volume, pc, mobile, blog_docs, ratio, grade, first_seen_at, last_seen_at)
       VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?)
       ON CONFLICT(keyword) DO UPDATE SET
         lookups = kw_lookups.lookups + 1,
         total_volume = excluded.total_volume,
         pc = excluded.pc,
         mobile = excluded.mobile,
         blog_docs = excluded.blog_docs,
         ratio = excluded.ratio,
         grade = excluded.grade,
         last_seen_at = excluded.last_seen_at`
    )
    .bind(cacheKey, result.total, result.pc, result.mobile, result.blogDocs, result.ratio, result.grade, nowMs, nowMs)
    .run();
}

// ───────────────────────── 핸들러 ─────────────────────────

async function handleHealth(env) {
  try {
    await env.DB.prepare('SELECT 1 AS one').first();
    return json({ ok: true, db: 'ok', runtime: 'cloudflare-pages-functions' });
  } catch (e) {
    return json({ ok: true, db: 'error', runtime: 'cloudflare-pages-functions' });
  }
}

function handleConfig(env) {
  const l = getLimits(env);
  return json({
    ok: true,
    siteUrl: SITE_URL,
    adsense: { enabled: ADSENSE_ENABLED, client: ADSENSE_CLIENT, slots: ADSENSE_SLOTS },
    limits: {
      cacheDays: l.cacheDays,
      rateWindowSec: l.rateWindowSec,
      rateMax: l.rateMax,
      searchadDailyLimit: l.searchadDailyLimit,
      blogDailyLimit: l.blogDailyLimit,
      maxKeywordLen: MAX_KEYWORD_LEN,
    },
  });
}

async function handleAnalyze(context, url, env) {
  const db = env.DB;
  const nowMs = Date.now();
  const keyword = normalizeKeyword(url.searchParams.get('keyword') || '');
  if (!keyword) {
    return json({ ok: false, error: 'invalid_keyword', message: `키워드는 1~${MAX_KEYWORD_LEN}자로 입력해 주세요.` }, 400);
  }

  // 1) IP 해시당 10분 30회 속도 제한
  const limits = getLimits(env);
  const ipHeader = context.request.headers.get('CF-Connecting-IP') || context.request.headers.get('X-Forwarded-For') || '';
  const ip = String(ipHeader).split(',')[0].trim() || 'unknown';
  const clientKey = 'kw-analyzer:' + (await sha256Hex(ip)).slice(0, 16);
  const windowStart = nowMs - limits.rateWindowMs;
  const rl = await db
    .prepare('SELECT COUNT(*) AS n FROM rate_events WHERE client_key = ? AND created_at >= ?')
    .bind(clientKey, windowStart)
    .first();
  const used = Number(rl && rl.n) || 0;
  if (used >= limits.rateMax) {
    const oldest = await db
      .prepare('SELECT MIN(created_at) AS t FROM rate_events WHERE client_key = ? AND created_at >= ?')
      .bind(clientKey, windowStart)
      .first();
    const base = Number(oldest && oldest.t) || windowStart;
    const retryAfterSec = Math.max(1, Math.ceil((base + limits.rateWindowMs - nowMs) / 1000));
    return json(
      {
        ok: false,
        error: 'rate_limited',
        message: `짧은 시간에 너무 많이 조회했어요. ${Math.max(1, Math.ceil(retryAfterSec / 60))}분 뒤에 다시 시도해 주세요.`,
        retryAfterSec,
      },
      429
    );
  }
  await db.prepare('INSERT INTO rate_events (client_key, created_at) VALUES (?, ?)').bind(clientKey, nowMs).run();
  await db.prepare('DELETE FROM rate_events WHERE created_at < ?').bind(nowMs - 24 * 3600 * 1000).run();

  // 2) 7일 캐시
  const cacheKey = keyword.toLowerCase();
  const cachedRow = await db
    .prepare('SELECT payload, expires_at FROM kw_cache WHERE cache_key = ? AND expires_at > ?')
    .bind(cacheKey, nowMs)
    .first();
  if (cachedRow) {
    let parsed = null;
    try {
      parsed = JSON.parse(cachedRow.payload);
    } catch (e) {
      parsed = null;
    }
    if (parsed && parsed.result) {
      await recordLookup(db, cacheKey, parsed.result, nowMs);
      return json({
        ok: true,
        cached: true,
        cacheUntil: new Date(Number(cachedRow.expires_at)).toISOString(),
        result: parsed.result,
        related: Array.isArray(parsed.related) ? parsed.related : [],
      });
    }
  }

  // 3) 일일 외부 API 호출 상한 가드
  const day = kstDayKey(nowMs);
  const usageRes = await db.prepare('SELECT source, calls FROM api_usage WHERE day = ?').bind(day).all();
  const usage = {};
  for (const r of (usageRes && usageRes.results) || []) usage[r.source] = Number(r.calls) || 0;
  if ((usage.searchad || 0) >= limits.searchadDailyLimit || (usage.blog || 0) >= limits.blogDailyLimit) {
    return json(
      { ok: false, error: 'daily_limit', message: '오늘의 무료 API 조회 한도에 도달했어요. 내일 다시 시도해 주세요.' },
      503
    );
  }
  if (
    !env.NAVER_SEARCH_ACCESS_LICENSE_KEY ||
    !env.NAVER_SEARCH_SECRET_KEY ||
    !env.NAVER_SEARCH_CUSTOMER_ID ||
    !env.NAVER_CLIENT_ID ||
    !env.NAVER_CLIENT_SECRET
  ) {
    return json({ ok: false, error: 'not_configured', message: '검색 API 설정이 준비되지 않았어요.' }, 503);
  }

  let keywordList;
  let blogTotal;
  try {
    [keywordList, blogTotal] = await Promise.all([
      naverKeywordTool(env, keyword, fetch, nowMs),
      naverBlogTotal(env, keyword, fetch),
    ]);
  } catch (e) {
    return json(
      { ok: false, error: 'upstream_error', message: '검색 데이터를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.' },
      502
    );
  }

  const row = pickKeywordRow(keyword, keywordList);
  const result = buildResult(keyword, row, blogTotal, nowMs);
  const related = buildRelated(keyword, keywordList, 10);
  const expiresAt = nowMs + limits.cacheTtlMs;

  await db.batch([
    db
      .prepare('INSERT OR REPLACE INTO kw_cache (cache_key, keyword, payload, created_at, expires_at) VALUES (?, ?, ?, ?, ?)')
      .bind(cacheKey, keyword, JSON.stringify({ result, related }), nowMs, expiresAt),
    db
      .prepare("INSERT INTO api_usage (day, source, calls) VALUES (?, 'searchad', 1) ON CONFLICT(day, source) DO UPDATE SET calls = api_usage.calls + 1")
      .bind(day),
    db
      .prepare("INSERT INTO api_usage (day, source, calls) VALUES (?, 'blog', 1) ON CONFLICT(day, source) DO UPDATE SET calls = api_usage.calls + 1")
      .bind(day),
  ]);
  await recordLookup(db, cacheKey, result, nowMs);

  // 만료 캐시·오래된 API 사용 기록 정리 (실패해도 응답에는 영향 없음)
  try {
    await db.batch([
      db.prepare('DELETE FROM kw_cache WHERE expires_at < ?').bind(nowMs),
      db.prepare('DELETE FROM api_usage WHERE day < ?').bind(kstDayKey(nowMs - 14 * 86400000)),
    ]);
  } catch (e) {
    /* noop */
  }

  return json({
    ok: true,
    cached: false,
    cacheUntil: new Date(expiresAt).toISOString(),
    result,
    related,
  });
}

async function handleTrending(env) {
  const db = env.DB;
  const res = await db
    .prepare('SELECT keyword, lookups, total_volume, pc, mobile, blog_docs, ratio, grade FROM kw_lookups')
    .all();
  const rows = ((res && res.results) || []).map((r) => ({
    keyword: r.keyword,
    lookups: Number(r.lookups) || 0,
    total: Number(r.total_volume) || 0,
    pc: Number(r.pc) || 0,
    mobile: Number(r.mobile) || 0,
    blogDocs: Number(r.blog_docs) || 0,
    ratio: Number(r.ratio) || 0,
    grade: r.grade || gradeFor(Number(r.ratio) || 0, Number(r.total_volume) || 0),
  }));
  const board = buildTrending(rows, SEED_KEYWORDS);
  return json({
    ok: true,
    day: kstDayKey(Date.now()),
    niche: board.niche,
    popular: board.popular,
    keywordCount: rows.length,
  });
}

function methodNotAllowed() {
  return json({ ok: false, error: 'method_not_allowed' }, 405);
}

export async function onRequest(context) {
  const { request, env } = context;
  const url = new URL(request.url);
  const path = url.pathname.replace(/^\/api\/?/, '').replace(/\/+$/, '');
  const method = (request.method || 'GET').toUpperCase();
  try {
    if (path === 'health') {
      if (method !== 'GET' && method !== 'HEAD') return methodNotAllowed();
      return handleHealth(env);
    }
    if (path === 'config') {
      if (method !== 'GET' && method !== 'HEAD') return methodNotAllowed();
      return handleConfig(env);
    }
    if (path === 'analyze') {
      if (method !== 'GET' && method !== 'HEAD') return methodNotAllowed();
      if (!env.DB) return json({ ok: false, error: 'db_error', message: '저장소 설정이 준비되지 않았어요.' }, 503);
      return handleAnalyze(context, url, env);
    }
    if (path === 'trending') {
      if (method !== 'GET' && method !== 'HEAD') return methodNotAllowed();
      if (!env.DB) return json({ ok: false, error: 'db_error', message: '저장소 설정이 준비되지 않았어요.' }, 503);
      return handleTrending(env);
    }
    return json({ ok: false, error: 'not_found' }, 404);
  } catch (e) {
    return json(
      { ok: false, error: 'server_error', message: '일시적인 오류가 발생했어요. 잠시 후 다시 시도해 주세요.' },
      500
    );
  }
}
