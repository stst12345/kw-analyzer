-- 🔍 키워드 황금비율 판독기 (kw.1yeol.com) — Cloudflare D1 schema (kw-analyzer-db)

-- kw_cache: 키워드별 판독 결과 7일 캐싱 (payload는 결과 JSON 문자열)
CREATE TABLE IF NOT EXISTS kw_cache (
  cache_key TEXT PRIMARY KEY,
  keyword TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_kw_cache_expires ON kw_cache(expires_at);

-- kw_lookups: 키워드별 누적 조회 기록 (인기/틈새 TOP 5 보드용, 개인 식별 정보 없음)
CREATE TABLE IF NOT EXISTS kw_lookups (
  keyword TEXT PRIMARY KEY,
  lookups INTEGER NOT NULL DEFAULT 0,
  total_volume INTEGER NOT NULL DEFAULT 0,
  pc INTEGER NOT NULL DEFAULT 0,
  mobile INTEGER NOT NULL DEFAULT 0,
  blog_docs INTEGER NOT NULL DEFAULT 0,
  ratio REAL NOT NULL DEFAULT 0,
  grade TEXT NOT NULL DEFAULT 'D',
  first_seen_at INTEGER NOT NULL,
  last_seen_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_kw_lookups_ratio ON kw_lookups(ratio DESC);
CREATE INDEX IF NOT EXISTS idx_kw_lookups_lookups ON kw_lookups(lookups DESC);

-- rate_events: IP 원문 대신 'kw-analyzer:' + SHA-256 16자 해시만 단기 보관
CREATE TABLE IF NOT EXISTS rate_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  client_key TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rate_events_key ON rate_events(client_key, created_at);

-- api_usage: 날짜별 외부 API(네이버 검색광고·블로그) 호출 횟수 — 일일 상한 가드
CREATE TABLE IF NOT EXISTS api_usage (
  day TEXT NOT NULL,
  source TEXT NOT NULL,
  calls INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (day, source)
);
