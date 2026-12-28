#!/usr/bin/env python3
"""[황금키워드 날짜별 모음] 정적 산출물 빌더.

data/golden/*.json (원본) →
  public/data/golden/index.json · public/data/golden/YYYY-MM-DD.json
  public/golden/index.html  (tools/golden.template.html + 최신 날짜 100개 정적 렌더 + JSON-LD)
  public/sitemap.xml 의 /golden/ lastmod 갱신

실행: python3 tools/build_golden.py
"""
from __future__ import annotations

import hashlib
import html
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import golden_core as core  # noqa: E402

ROOT = core.ROOT
PUBLIC = ROOT / "public"
TOOLS = ROOT / "tools"
SITE_URL = "https://kw.1yeol.com"
GOLDEN_URL = SITE_URL + "/golden/"
OG_IMAGE = SITE_URL + "/og-image.png"

SITE_DATA = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
ADS = SITE_DATA["adsense"]
SLOTS = ADS["slots"]

PH = re.compile(r"\[\[([A-Za-z0-9_.]+)\]\]")

FAQ = [
    (
        "황금키워드는 어떤 기준으로 모았나요?",
        "매일 저녁 10시 공개 키워드 자료(부티크인포 키워드센터 · 머니대외비 실시간 급상승 · 네이버 카페 황금키워드 등)에서 "
        "그날 새로 뜬 키워드 100개를 추려 날짜별로 정리합니다. 월검색량과 블로그 문서수는 수집 시점의 값입니다.",
    ),
    (
        "월검색량·문서수가 '—'로 나온 키워드는 뭔가요?",
        "실시간 급상승·홈판 실시간처럼 수집원이 검색량·문서수를 제공하지 않은 키워드입니다. "
        "옆의 「분석」 버튼을 누르면 판독기에서 지금 수치를 새로 계산해 보여드립니다.",
    ),
    (
        "황금비율은 어떻게 계산했나요?",
        "월검색량(총 검색량)을 블로그 문서수로 나눈 값입니다. 판독기와 같은 기준으로 0.20 이상 S, 0.07 이상 A, 0.03 이상 B, "
        "0.01 이상 C, 그 미만은 D로 보면 됩니다. 수치가 없는 키워드는 계산하지 않고 '—'로 표시합니다.",
    ),
    (
        "「분석」 버튼을 누르면 어떻게 되나요?",
        "kw.1yeol.com 황금비율 판독기로 이동해 그 키워드를 자동으로 판독합니다. 현재의 PC·모바일 월검색량, 블로그 문서수, "
        "황금비율, 포화도 등급(S~D), 연관 키워드 TOP 10을 한 번에 볼 수 있습니다.",
    ),
    (
        "수집하지 않은 날짜는 왜 없나요?",
        "매일 저녁 수집이 실제로 저장된 날짜만 표시합니다. 날짜 선택 목록에 있는 날짜만 데이터가 있고, 각 날짜의 키워드 개수도 함께 표시됩니다.",
    ),
]


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def asset_ver(path: pathlib.Path) -> str:
    if not path.is_file():
        return "0"
    return hashlib.md5(path.read_bytes()).hexdigest()[:8]


def fmt_count(n) -> str:
    return f"{int(n):,}"


def build_jsonld(index: dict, latest_payload: dict) -> dict:
    items = [
        {
            "@type": "ListItem",
            "position": it["rank"],
            "name": it["keyword"],
            "url": SITE_URL + "/?q=" + core._quote(it["keyword"]),
        }
        for it in latest_payload["items"]
    ]
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "CollectionPage",
                "name": "황금키워드 날짜별 모음",
                "url": GOLDEN_URL,
                "description": "매일 저녁 수집한 황금키워드 100개를 날짜별·카테고리별로 모아 원클릭으로 황금비율을 판독하는 페이지",
                "inLanguage": "ko",
                "isPartOf": {"@type": "WebSite", "name": "키워드 황금비율 판독기", "url": SITE_URL + "/"},
                "mainEntity": {
                    "@type": "ItemList",
                    "name": f"{index['latest']} 황금키워드 {latest_payload['count']}개",
                    "numberOfItems": latest_payload["count"],
                    "itemListElement": items,
                },
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "키워드 황금비율 판독기", "item": SITE_URL + "/"},
                    {"@type": "ListItem", "position": 2, "name": "황금키워드", "item": GOLDEN_URL},
                ],
            },
            {
                "@type": "FAQPage",
                "inLanguage": "ko",
                "mainEntity": [
                    {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
                    for q, a in FAQ
                ],
            },
        ],
    }


def render_template(index: dict, payloads: dict) -> str:
    latest = index["latest"]
    latest_payload = payloads[latest]
    dates_desc = list(reversed(index["dates"]))

    date_options = "\n".join(
        f'          <option value="{esc(d["date"])}"{" selected" if d["date"] == latest else ""}>'
        f'{esc(d["date"])} · {d["count"]}개</option>'
        for d in dates_desc
    )
    cats = index["categories"]
    latest_counts = latest_payload["categories"]
    chips = [
        f'<button type="button" class="filter-chip is-active" data-cat="all" aria-pressed="true">'
        f'전체 <span class="chip-count">{latest_payload["count"]}</span></button>'
    ]
    for c in cats:
        chips.append(
            f'<button type="button" class="filter-chip" data-cat="{c["id"]}" aria-pressed="false" title="{esc(c["desc"])}">'
            f'{esc(c["label"])} <span class="chip-count">{latest_counts.get(c["id"], 0)}</span></button>'
        )
    category_chips = "\n          ".join(chips)
    rows = "\n".join(core.row_html(it) for it in latest_payload["items"])
    faq_html = "\n      ".join(
        f'<details class="faq-item"><summary>{esc(q)}</summary><p>{esc(a)}</p></details>' for q, a in FAQ
    )
    first_date = index["dates"][0]["date"]
    range_text = first_date if first_date == latest else f"{first_date} ~ {latest}"
    title = f"황금키워드 날짜별 모음 — 매일 100개 수집 키워드 | kw.1yeol.com"
    description = (
        f"매일 저녁 수집한 황금키워드 100개를 날짜별로 모았습니다. {range_text} 총 {fmt_count(index['total'])}개를 "
        "황금키워드·생활/금융·지식/IT·이슈·쇼핑/쿠팡 카테고리와 검색어로 찾고, 클릭 한 번으로 황금비율 판독기에서 분석하세요."
    )

    mapping = {
        "styleVer": esc(asset_ver(PUBLIC / "style.css")),
        "goldenJsVer": esc(asset_ver(PUBLIC / "golden" / "golden.js")),
        "title": esc(title),
        "description": esc(description),
        "canonical": esc(GOLDEN_URL),
        "ogImage": esc(OG_IMAGE),
        "adClient": esc(ADS["client"]),
        "adTop": esc(SLOTS["top"]),
        "adMid": esc(SLOTS["mid"]),
        "adBottom": esc(SLOTS["bottom"]),
        "dateOptionsHtml": date_options,
        "categoryChipsHtml": category_chips,
        "rowsHtml": rows,
        "faqHtml": faq_html,
        "latestDate": esc(latest),
        "latestCount": esc(latest_payload["count"]),
        "totalCount": esc(fmt_count(index["total"])),
        "dateCount": esc(index["dateCount"]),
        "rangeText": esc(range_text),
        "sourceNote": esc(index["sourceNote"]),
    }

    template = (TOOLS / "golden.template.html").read_text(encoding="utf-8")

    def sub(m):
        key = m.group(1)
        if key not in mapping:
            raise KeyError(f"missing placeholder: {key}")
        return mapping[key]

    out = PH.sub(sub, template)
    jsonld = build_jsonld(index, latest_payload)
    out = out.replace("<!--JSONLD-->", json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/"))
    if "[[" in out:
        raise ValueError("unreplaced placeholders remain")
    return out


def update_sitemap(latest: str) -> None:
    path = PUBLIC / "sitemap.xml"
    if not path.exists():
        return
    xml = path.read_text(encoding="utf-8")
    block_re = re.compile(r"<url>\s*<loc>https://kw\.1yeol\.com/golden/</loc>.*?</url>", re.S)
    new_block = (
        "  <url>\n"
        f"    <loc>https://kw.1yeol.com/golden/</loc>\n"
        f"    <lastmod>{latest}</lastmod>\n"
        "    <changefreq>daily</changefreq>\n"
        "    <priority>0.9</priority>\n"
        "  </url>"
    )
    if block_re.search(xml):
        xml = block_re.sub(new_block, xml, count=1)
    elif "</urlset>" in xml:
        xml = xml.replace("</urlset>", new_block + "\n</urlset>")
    else:
        raise ValueError("sitemap.xml 형식이 예상과 다릅니다")
    path.write_text(xml, encoding="utf-8")


def main() -> int:
    index, payloads = core.load_dataset()
    if not index or not payloads:
        print("[error] data/golden/index.json 이 없습니다. 먼저 tools/sync_golden_from_doc.py 를 실행하세요.", file=sys.stderr)
        return 1

    # 무결성 검증
    for d in index["dates"]:
        p = payloads.get(d["date"])
        if not p:
            print(f"[error] {d['date']} 데이터 파일이 없습니다", file=sys.stderr)
            return 1
        if p.get("count") != len(p.get("items", [])) or p["count"] != d["count"]:
            print(f"[error] {d['date']} 개수 불일치: index {d['count']} / items {len(p.get('items', []))}", file=sys.stderr)
            return 1
        for it in p["items"]:
            if it["category"] not in core.CATEGORY_IDS:
                print(f"[error] {d['date']} {it['rank']} 알 수 없는 카테고리 {it['category']}", file=sys.stderr)
                return 1
            if not it.get("keyword"):
                print(f"[error] {d['date']} {it['rank']} 빈 키워드", file=sys.stderr)
                return 1
    latest = index["latest"]
    if latest not in payloads:
        print("[error] latest 날짜 데이터가 없습니다", file=sys.stderr)
        return 1

    # public/data/golden 배포용 JSON
    core.PUBLIC_GOLDEN.mkdir(parents=True, exist_ok=True)
    for date, p in payloads.items():
        (core.PUBLIC_GOLDEN / f"{date}.json").write_text(
            json.dumps(p, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
        )
    (core.PUBLIC_GOLDEN / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )

    # public/golden/index.html
    out_dir = PUBLIC / "golden"
    out_dir.mkdir(parents=True, exist_ok=True)
    html_out = render_template(index, payloads)
    (out_dir / "index.html").write_text(html_out, encoding="utf-8")

    update_sitemap(latest)

    print(
        f"wrote public/golden/index.html ({len(html_out):,} bytes) · public/data/golden/*.json "
        f"({index['dateCount']} dates, {index['total']} keywords) · sitemap /golden/ lastmod={latest}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
