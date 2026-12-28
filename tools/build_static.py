#!/usr/bin/env python3
"""🔍 키워드 황금비율 판독기 (kw.1yeol.com) — 정적 산출물 빌더.

data/site_data.json(단일 원본) + tools/index.template.html →
public/index.html · public/data.js
나머지 정적 파일(privacy.html·robots.txt·sitemap.xml·ads.txt·404.html·_headers·og-image.png)은
public에 직접 둔다.
"""
from __future__ import annotations

import hashlib
import html
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
PUBLIC = ROOT / "public"
TOOLS = ROOT / "tools"

SITE_URL = DATA["site"]["url"].rstrip("/")
ADS = DATA["adsense"]
SLOTS = ADS["slots"]
PH = re.compile(r"\[\[([A-Za-z0-9_.]+)\]\]")


def esc(s: str) -> str:
    return html.escape(str(s), quote=True)


def asset_ver(path: pathlib.Path) -> str:
    """정적 자산 캐시 버스터 — Cloudflare Pages 엗지 캐시(4시간)를 피하려고 참조 URL에 내용 해시를 붙인다."""
    if not path.is_file():
        return "0"
    return hashlib.md5(path.read_bytes()).hexdigest()[:8]


def build_jsonld() -> dict:
    faq = [
        {
            "@type": "Question",
            "name": f["q"],
            "acceptedAnswer": {"@type": "Answer", "text": f["a"]},
        }
        for f in DATA["faq"]
    ]
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebApplication",
                "name": DATA["site"]["name"],
                "url": SITE_URL + "/",
                "description": DATA["site"]["description"],
                "applicationCategory": "UtilityApplication",
                "operatingSystem": "Any",
                "inLanguage": "ko",
                "isAccessibleForFree": True,
                "browserRequirements": "JavaScript 지원 브라우저",
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "KRW"},
                "featureList": [
                    "월검색량(PC·모바일) 조회",
                    "네이버 블로그 문서수 조회",
                    "황금비율(검색량÷문서수) 계산",
                    "포화도 등급 S~D 판정",
                    "연관 키워드 TOP 10",
                    "결과 복사·CSV 다운로드",
                    "오늘의 틈새 키워드 TOP 5",
                    "날짜별 황금키워드 모음",
                ],
            },
            {"@type": "FAQPage", "inLanguage": "ko", "mainEntity": faq},
        ],
    }


def render(template: str, mapping: dict, jsonld: dict) -> str:
    def sub(m):
        key = m.group(1)
        if key not in mapping:
            raise KeyError(f"missing placeholder: {key}")
        return mapping[key]

    out = PH.sub(sub, template)
    out = out.replace("<!--JSONLD-->", json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/"))
    left = PH.findall(out)
    if left:
        raise ValueError(f"unreplaced placeholders: {left}")
    return out


def build_data_js() -> str:
    payload = {
        "site": DATA["site"],
        "adsense": ADS,
        "limits": DATA["limits"],
        "examples": DATA["examples"],
        "grades": DATA["grades"],
        "guide": DATA["guide"],
    }
    return (
        "// 🔍 키워드 황금비율 판독기 — data/site_data.json에서 생성된 파일 (직접 수정하지 마세요)\n"
        "window.KW_CONFIG = " + json.dumps(payload, ensure_ascii=False) + ";\n"
    )


def main() -> None:
    site = DATA["site"]
    examples_html = "\n        ".join(
        f'<button type="button" class="example-chip" data-keyword="{esc(k)}">{esc(k)}</button>'
        for k in DATA["examples"]
    )
    grade_rows = "\n            ".join(
        f'<tr><td><span class="grade-dot" data-grade="{esc(g["id"])}">{esc(g["id"])}</span></td>'
        f'<td><strong>{esc(g["label"])}</strong></td><td>{esc(g["range"])}</td><td>{esc(g["desc"])}</td></tr>'
        for g in DATA["grades"]
    )
    guide_notes = "\n        ".join(f"<li>{esc(n)}</li>" for n in DATA["guide"]["notes"])
    golden_summary = ""
    golden_index_path = ROOT / "data" / "golden" / "index.json"
    if golden_index_path.is_file():
        gi = json.loads(golden_index_path.read_text(encoding="utf-8"))
        if gi.get("total"):
            golden_summary = f"{gi['total']:,}개 · {gi.get('dateCount', len(gi.get('dates', [])))}일 수집"
    faq_html = "\n      ".join(
        f'<details class="faq-item"><summary>{esc(f["q"])}</summary><p>{esc(f["a"])}</p></details>'
        for f in DATA["faq"]
    )
    data_js = build_data_js()
    data_ver = hashlib.md5(data_js.encode("utf-8")).hexdigest()[:8]
    mapping = {
        "styleVer": asset_ver(PUBLIC / "style.css"),
        "appVer": asset_ver(PUBLIC / "app.js"),
        "dataVer": data_ver,
        "title": esc(site["title"]),
        "description": esc(site["description"]),
        "shortDescription": esc(site["shortDescription"]),
        "canonical": esc(SITE_URL + "/"),
        "ogImage": esc(site["ogImage"]),
        "ad.client": esc(ADS["client"]),
        "ad.top": esc(SLOTS["top"]),
        "ad.mid": esc(SLOTS["mid"]),
        "ad.bottom": esc(SLOTS["bottom"]),
        "examplesHtml": examples_html,
        "gradeRowsHtml": grade_rows,
        "guideNotesHtml": guide_notes,
        "faqHtml": faq_html,
        "formula": esc(DATA["guide"]["formula"]),
        "goldenSummary": esc(golden_summary),
    }
    template = (TOOLS / "index.template.html").read_text(encoding="utf-8")
    index_html = render(template, mapping, build_jsonld())
    (PUBLIC / "index.html").write_text(index_html, encoding="utf-8")
    (PUBLIC / "data.js").write_text(data_js, encoding="utf-8")
    print("wrote public/index.html", len(index_html), "bytes")
    print("wrote public/data.js", len(data_js), "bytes")


if __name__ == "__main__":
    main()
