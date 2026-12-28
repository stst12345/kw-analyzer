#!/usr/bin/env python3
"""[황금키워드] 구글 독스 내보내기(txt) → data/golden/YYYY-MM-DD.json + index.json 동기화.

사용:
    gog --readonly docs export 1u5e3R3-n4T3ZBZ6K9XW9kTdSsBpBdu4GWmLLxHsglq4 --format txt --out tmp/golden-doc.txt
    python3 tools/sync_golden_from_doc.py --doc-file tmp/golden-doc.txt
    python3 tools/sync_golden_from_doc.py --doc-file tmp/golden-doc.txt --date 2026-12-28   # 한 날짜만
    python3 tools/build_golden.py                                                          # public/로 빌드

- 독스의 `[YYYY-MM-DD 추가 N개]` 구역만 읽는다. 그 밖의 내용(메모·계정 등)은 옮기지 않는다.
- 같은 날짜 파일이 있으면 독스 내용으로 덮어쓴다(멱등).
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import golden_core as core  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="구글 독스 황금키워드 수집분 → data/golden JSON 동기화")
    ap.add_argument("--doc-file", required=True, help="gog docs export --format txt 결과 파일")
    ap.add_argument("--date", default=None, help="이 날짜(YYYY-MM-DD)만 반영")
    ap.add_argument("--out-dir", default=str(core.DATA_GOLDEN), help="출력 폴더 (기본 data/golden)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    doc_path = pathlib.Path(args.doc_file)
    if not doc_path.is_file():
        print(f"[error] doc export 파일이 없습니다: {doc_path}", file=sys.stderr)
        return 2
    text = doc_path.read_text(encoding="utf-8", errors="replace")
    try:
        sections = core.parse_doc_sections(text)
    except core.GoldenParseError as e:
        print(f"[error] 파싱 실패: {e}", file=sys.stderr)
        return 1

    out_dir = pathlib.Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    targets = sorted(sections)
    if args.date:
        if args.date not in sections:
            print(f"[error] 독스에 [{args.date} 추가 N개] 구역이 없습니다. 있는 날짜: {', '.join(targets)}", file=sys.stderr)
            return 1
        targets = [args.date]

    written = []
    for date in targets:
        payload = dict(sections[date])
        warnings = payload.pop("_warnings", [])
        core.write_json(out_dir / f"{date}.json", payload)
        written.append((date, payload["count"]))
        if warnings and not args.quiet:
            for w in sorted(set(warnings)):
                print(f"  [warn] {date}: {w}")

    # index.json은 폴더 전체 날짜 파일로 다시 계산
    all_payloads = {}
    for p in sorted(out_dir.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].json")):
        all_payloads[p.stem] = json.loads(p.read_text(encoding="utf-8"))
    index = core.dataset_index(all_payloads)
    core.write_json(out_dir / "index.json", index)

    if not args.quiet:
        for date, n in written:
            p = all_payloads[date]
            cats = " ".join(f"{core.CATEGORY_LABEL[c]}:{p['categories'][c]}" for c in core.CATEGORY_IDS)
            print(f"[ok] {date}: {n}개 ({cats})")
        print(f"[ok] index.json: 날짜 {index['dateCount']}일 · 총 {index['total']}개 · 최신 {index['latest']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
