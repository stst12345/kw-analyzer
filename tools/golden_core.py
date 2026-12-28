#!/usr/bin/env python3
"""[황금키워드 날짜별 모음] 공통 코어 — 구글 독스 내보내기 파싱 · 분류 · 데이터 규격.

구글 독스 「키워드 」의 날짜별 수집 구역(예: `[2026-12-27 추가 100개]`)을
`data/golden/YYYY-MM-DD.json` 규격으로 변환한다.

수집 항목 한 줄 형식(독스 원문):
    1. 키워드 | 월 검색량 | 블로그 문서수 | 비고  (출처 분류)
예:
    4. 짝남 꼬시는 법 | 190 | 336 | B등급(분야 대비 한산) · 요리·레시피  (비주류 황금)
    42. 음악회 시간 | 480 | 9,120 | A급 연금  (주제별(공연·전시))

⚠️ 검색 키워드·분류·수집 날짜만 옮긴다. 독스의 다른 내용(메모·계정·키 등)은 읽지 않는다.
"""
from __future__ import annotations

import datetime
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA_GOLDEN = ROOT / "data" / "golden"
PUBLIC_GOLDEN = ROOT / "public" / "data" / "golden"

# 노출 순서 = 필터 칩 순서
CATEGORIES = [
    {"id": "golden", "label": "황금키워드", "desc": "황금키워드 · 비주류 황금 · 카페 발굴 키워드"},
    {"id": "life", "label": "생활/금융", "desc": "애드센스 · 정책지원 · 연금형 롱테일 · 생활정보 키워드"},
    {"id": "knowledge", "label": "지식/IT", "desc": "IT · 어학 · 교육 · 문화 · 여가 지식 키워드"},
    {"id": "issue", "label": "이슈", "desc": "실시간 급상승 · 홈판 실시간 · 연예 · 방송 · 사회 이슈"},
    {"id": "shop", "label": "쇼핑/쿠팡", "desc": "제휴마케팅 · 상품리뷰 · 패션 · 비밀 키워드"},
]
CATEGORY_IDS = [c["id"] for c in CATEGORIES]
CATEGORY_LABEL = {c["id"]: c["label"] for c in CATEGORIES}

# 독스 출처 분류 → 사이트 카테고리
SOURCE_TO_CATEGORY = {
    "황금키워드": "golden",
    "비주류 황금": "golden",
    "네이버카페 12/14": "golden",
    "애드센스": "life",
    "정책신호형": "life",
    "정책신호형 애드센스": "life",
    "네이버 mate": "life",
    "연금형 롱테일": "life",
    "월별 시즌성": "life",
    "홈판 실시간": "issue",
    "실시간 급상승": "issue",
    "제휴마케팅": "shop",
    "비밀 키워드": "shop",
}

# '주제별(토픽)' 출처의 토픽 → 카테고리
TOPIC_TO_CATEGORY = {
    # 생활/금융
    "일상·생각": "life", "건강·의학": "life", "육아·결혼": "life", "자동차": "life",
    "인테리어·DIY": "life", "요리·레시피": "life", "맛집": "life", "반려동물": "life",
    "원예·재배": "life", "비즈니스·경제": "life",
    # 이슈
    "사회·정치": "issue", "스타·연예인": "issue", "방송": "issue", "드라마": "issue",
    "영화": "issue", "음악": "issue", "스포츠": "issue",
    # 쇼핑/쿠팡
    "상품리뷰": "shop", "패션·미용": "shop",
    # 지식/IT
    "IT·컴퓨터": "knowledge", "어학·외국어": "knowledge", "교육·학문": "knowledge",
    "문학·책": "knowledge", "사진": "knowledge", "미술·디자인": "knowledge", "취미": "knowledge",
    "게임": "knowledge", "만화·애니": "knowledge", "공연·전시": "knowledge",
    "국내여행": "knowledge", "세계여행": "knowledge", "좋은글·이미지": "knowledge",
}

HEADER_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2})\s*추가\s*(\d+)\s*개\]\s*$")
ITEM_RE = re.compile(r"^(\d+)\.\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*$")
MISSING = "수치 미기재"


class GoldenParseError(ValueError):
    """독스 원문에서 날짜별 수집 구역을 읽지 못했을 때."""


def _parse_int(raw: str):
    s = (raw or "").strip()
    if not s or s == MISSING:
        return None
    if "미기재" in s or "없음" in s:
        return None
    digits = re.sub(r"[^\d]", "", s)
    if not digits:
        return None
    return int(digits)


def _split_note(note_raw: str):
    """'점수 244  (황금키워드)' → (note='점수 244', source='황금키워드', topic=None).

    'S급 연금  (주제별(공연·전시))' → (note='S급 연금', source='주제별', topic='공연·전시').
    """
    n = re.sub(r"\s+", " ", (note_raw or "")).strip()
    if not n.endswith(")"):
        return n, None, None
    depth = 0
    start = -1
    for k in range(len(n) - 1, -1, -1):
        c = n[k]
        if c == ")":
            depth += 1
        elif c == "(":
            depth -= 1
            if depth == 0:
                start = k
                break
    if start < 0:
        return n, None, None
    inner = n[start + 1 : -1].strip()
    before = n[:start].strip()
    m = re.match(r"^주제별\s*\((.+)\)$", inner)
    if m:
        return before, "주제별", m.group(1).strip()
    return before, inner, None


def categorize(source, topic):
    """(category_id, warning) — 모르는 분류는 조용히 넘기지 않고 경고를 남긴다."""
    if source == "주제별":
        if topic in TOPIC_TO_CATEGORY:
            return TOPIC_TO_CATEGORY[topic], None
        return "knowledge", f"unknown topic {topic!r} → knowledge"
    if source in SOURCE_TO_CATEGORY:
        return SOURCE_TO_CATEGORY[source], None
    return "golden", f"unknown source {source!r} → golden"


def build_item(rank: int, keyword: str, search_raw: str, docs_raw: str, note_raw: str):
    keyword = re.sub(r"\s+", " ", keyword).strip()
    note, source, topic = _split_note(note_raw)
    category, warning = categorize(source, topic)
    search = _parse_int(search_raw)
    docs = _parse_int(docs_raw)
    ratio = None
    if search is not None and docs is not None and docs > 0:
        ratio = round(search / docs, 4)
    return {
        "rank": rank,
        "keyword": keyword,
        "search": search,
        "docs": docs,
        "ratio": ratio,
        "category": category,
        "source": source,
        "topic": topic,
        "note": note,
    }, warning


def parse_doc_sections(text: str):
    """독스 txt 내보내기에서 `[YYYY-MM-DD 추가 N개]` 구역을 모두 뽑는다.

    반환: {date: {"date", "count", "categories", "items"}} (날짜 오름차순 dict)
    """
    text = text.replace("\r", "")
    if text.startswith("\ufeff"):
        text = text[1:]
    lines = text.split("\n")
    headers = []
    for i, line in enumerate(lines):
        m = HEADER_RE.match(line.strip())
        if m:
            headers.append((i, m.group(1), int(m.group(2))))

    out = {}
    for hi, (start, date, declared) in enumerate(headers):
        # 구역 끝: 다음 `[` 로 시작하는 줄 또는 `※` 안내 줄
        end = len(lines)
        for j in range(start + 1, len(lines)):
            s = lines[j].strip()
            if s.startswith("[") or s.startswith("※"):
                end = j
                break
        items = []
        warnings = []
        bad_lines = []
        for line in lines[start + 1 : end]:
            s = line.strip()
            if not s:
                continue
            m = ITEM_RE.match(s)
            if not m:
                continue
            num = int(m.group(1))
            if not (1 <= num <= declared + 50):
                continue
            item, warning = build_item(num, m.group(2), m.group(3), m.group(4), m.group(5))
            items.append(item)
            if warning:
                warnings.append(warning)
        if not items:
            continue
        nums = [it["rank"] for it in items]
        if nums != list(range(1, len(items) + 1)):
            raise GoldenParseError(
                f"{date}: 번호가 1..{len(items)} 연속이 아닙니다 (첫 {nums[:3]}, 끝 {nums[-3:]}, 원문 {len(items)}줄)"
            )
        if len(items) != declared:
            raise GoldenParseError(f"{date}: 헤더는 {declared}개인데 항목은 {len(items)}개입니다")
        counts = {cid: 0 for cid in CATEGORY_IDS}
        for it in items:
            counts[it["category"]] += 1
        out[date] = {
            "date": date,
            "count": len(items),
            "categories": counts,
            "items": items,
            "_warnings": warnings,
        }
    if not out:
        raise GoldenParseError("날짜별 수집 구역(`[YYYY-MM-DD 추가 N개]`)을 찾지 못했습니다")
    return out


def write_json(path: pathlib.Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def dataset_index(date_payloads: dict, generated_at: str | None = None) -> dict:
    """data/golden/index.json — 날짜 목록 · 카테고리 정의 · 총계."""
    dates = []
    totals = {cid: 0 for cid in CATEGORY_IDS}
    for date in sorted(date_payloads):
        p = date_payloads[date]
        dates.append({"date": date, "count": p["count"], "categories": p["categories"]})
        for cid in CATEGORY_IDS:
            totals[cid] += p["categories"].get(cid, 0)
    if generated_at is None:
        kst = datetime.timezone(datetime.timedelta(hours=9))
        generated_at = datetime.datetime.now(kst).replace(microsecond=0).isoformat()
    return {
        "generatedAt": generated_at,
        "latest": dates[-1]["date"] if dates else None,
        "total": sum(d["count"] for d in dates),
        "dateCount": len(dates),
        "dates": dates,
        "categories": CATEGORIES,
        "categoryTotals": totals,
        "sourceNote": (
            "구글 독스 「키워드 」의 날짜별 수집 구역([YYYY-MM-DD 추가 N개])에 기록된 "
            "검색 키워드·월검색량·블로그 문서수·출처 분류만 옮긴 목록입니다. "
            "수치는 수집 시점 기준이며, 최신 수치는 「분석」 버튼으로 판독기에서 확인하세요."
        ),
    }


def load_dataset(data_dir: pathlib.Path | None = None):
    """data/golden/*.json 읽기 → (index, {date: payload})."""
    base = data_dir or DATA_GOLDEN
    index_path = base / "index.json"
    if not index_path.is_file():
        return None, {}
    index = json.loads(index_path.read_text(encoding="utf-8"))
    payloads = {}
    for d in index.get("dates", []):
        p = base / f"{d['date']}.json"
        if p.is_file():
            payloads[d["date"]] = json.loads(p.read_text(encoding="utf-8"))
    return index, payloads


def fmt_num(n) -> str:
    if n is None:
        return "—"
    return f"{int(n):,}"


def fmt_ratio(r) -> str:
    if r is None:
        return "—"
    v = float(r)
    if v >= 1:
        return f"{v:.2f}"
    if v >= 0.01:
        return f"{v:.3f}"
    if v > 0:
        return (f"{v:.4f}").rstrip("0").rstrip(".")
    return "0"


def source_label(item: dict) -> str:
    src = item.get("source") or "미분류"
    topic = item.get("topic")
    if src == "주제별" and topic:
        return f"주제별 · {topic}"
    return src


def row_html(item: dict) -> str:
    """정적 첫 렌더용 행 HTML (golden.js의 renderRow와 같은 구조)."""
    import html as _html
    esc = lambda s: _html.escape(str(s), quote=True)
    kw = item["keyword"]
    meta_bits = []
    if item.get("note"):
        meta_bits.append(item["note"])
    meta_bits.append(source_label(item))
    ratio = item.get("ratio")
    ratio_html = (
        f'<strong>{esc(fmt_ratio(ratio))}</strong>' if ratio is not None else '<span class="gk-muted">—</span>'
    )
    return (
        f'<tr data-cat="{esc(item["category"])}">'
        f'<td class="rank">{item["rank"]}</td>'
        f'<td class="gk-kw"><strong class="gk-keyword">{esc(kw)}</strong>'
        f'<span class="gk-meta">{esc(" · ".join(meta_bits))}</span></td>'
        f'<td class="num" data-label="월검색량">{esc(fmt_num(item.get("search")))}</td>'
        f'<td class="num" data-label="문서수">{esc(fmt_num(item.get("docs")))}</td>'
        f'<td class="num" data-label="황금비율">{ratio_html}</td>'
        f'<td class="gk-actions">'
        f'<a class="mini-analyze" href="/?q={esc(_quote(kw))}" data-analyze="{esc(kw)}">분석</a>'
        f'<button type="button" class="mini-copy" data-copy="{esc(kw)}">복사</button>'
        f"</td></tr>"
    )


def _quote(s: str) -> str:
    import urllib.parse
    return urllib.parse.quote(s, safe="")
