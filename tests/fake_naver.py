#!/usr/bin/env python3
"""🔍 키워드 황금비율 판독기 — 테스트용 결정적 FakeNaverClient + 픽스처."""
from __future__ import annotations

import re
import sys
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from local_server import NaverError, searchad_keyword  # noqa: E402


def row(rel, pc, mobile, comp="중간", pc_clk=1.0, mo_clk=2.0, depth=5):
    return {
        "relKeyword": rel,
        "monthlyPcQcCnt": pc,
        "monthlyMobileQcCnt": mobile,
        "plAvgDepth": depth,
        "compIdx": comp,
        "monthlyAvePcClkCnt": pc_clk,
        "monthlyAveMobileClkCnt": mo_clk,
        "monthlyAvePcCtr": 0.1,
        "monthlyAveMobileCtr": 0.2,
    }


_related_hwan = [
    ("연말정산환급금계산기", 3000, 6000, "높음"),
    ("연말정산환급금조회", 1500, 4000, "중간"),
    ("연말정산환급금일정", 1100, 3000, "낮음"),
    ("연말정산환급금계산", 800, 2400, "중간"),
    ("연말정산환급금신청", 600, 1800, "낮음"),
    ("연말정산환급금입금일", 500, 1400, "중간"),
    ("연말정산환급금지급일", 400, 1100, "중간"),
    ("연말정산환급금얼마", 300, 700, "낮음"),
    ("연말정산환급금계산방법", 200, 500, "낮음"),
    ("관련키워드1", 200, 400, "낮음"),
    ("연말정산환급금조회방법", 150, 350, "낮음"),
    ("연말정산환급금소득기준", 100, 300, "낮음"),
    ("연말정산환급금대상", 100, 200, "낮음"),
]

FIXTURE = {
    "연말정산환급금": {
        "keywordList": [row("연말정산환급금", 1040, 2450, "중간", 1.2, 3.4, 3)]
        + [row(n, p, m, c) for n, p, m, c in _related_hwan]
        + [row("연말정산환급금계산기", 1, 1, "낮음")],  # 중복(대소문자/중복 제거 확인용)
        "blogTotal": 389397,
    },
    "중도상환수수료계산기": {
        "keywordList": [
            row("중도상환수수료계산기", 3670, 7670, "낮음", 0.5, 2.5, 0),
            row("중도상환수수료계산", 300, 500, "중간"),
            row("중도상환수수료면제", 200, 400, "낮음"),
            row("중도상환수수료율", 100, 200, "낮음"),
        ],
        "blogTotal": 41881,
    },
    "세종 커튼": {
        "keywordList": [
            row("세종커튼", 170, 780, "높음", 0.5, 7.4, 10),
            row("세종시블라인드", 120, 400, "중간"),
        ],
        "blogTotal": 129738,
    },
    "세종커튼": {
        "keywordList": [
            row("세종커튼", 170, 780, "높음", 0.5, 7.4, 10),
            row("세종시블라인드", 120, 400, "중간"),
        ],
        "blogTotal": 129738,
    },
    "희귀키워드": {
        "keywordList": [row("희귀키워드", "< 10", "< 10", "낮음", 0.0, 0.0, 0)],
        "blogTotal": 50,
    },
    "데이터없음": {"keywordList": [], "blogTotal": 500},
    "관련키워드1": {
        "keywordList": [row("관련키워드1", 200, 400, "낮음", 0.3, 0.7, 2)],
        "blogTotal": 10000,
    },
    "연말정산환급금계산기": {
        "keywordList": [
            row("연말정산환급금계산기", 3000, 6000, "높음", 0.6, 4.2, 6),
            row("연말정산환급금조회", 1500, 4000, "중간"),
        ],
        "blogTotal": 200000,
    },
    "아이폰배터리교체비용": {
        "keywordList": [row("아이폰배터리교체비용", 1920, 13700, "높음", 1.0, 9.0, 10)],
        "blogTotal": 198968,
    },
    "뽀모도로": {
        "keywordList": [row("뽀모도로", 1410, 6220, "중간", 0.8, 5.0, 8)],
        "blogTotal": 104980,
    },
    "청약가점계산기": {
        "keywordList": [row("청약가점계산기", 340, 920, "낮음", 0.5, 1.5, 0)],
        "blogTotal": 31159,
    },
    "롯데리아메뉴추천": {
        "keywordList": [row("롯데리아메뉴추천", 890, 3870, "낮음", 0.4, 2.0, 1)],
        "blogTotal": 324683,
    },
    # UI 테스트: 공백이 있는 키워드의 매칭(연말정산 환급금 → 연말정산환급금 행)
    "연말정산 환급금": {
        "keywordList": [row("연말정산환급금", 1040, 2450, "중간", 1.2, 3.4, 3)]
        + [row(n, p, m, c) for n, p, m, c in _related_hwan[:3]],
        "blogTotal": 389397,
    },
}

_TEST_KW = re.compile(r"^테스트키워드(\d+)$")


class FakeNaverClient:
    """결정적 가짜 네이버 클라이언트. calls에 (method, keyword) 기록."""

    def __init__(self, data=None, fail=None, calls=None, configured=True):
        self.data = FIXTURE if data is None else data
        self.fail = fail  # None | 'keyword_tool' | 'blog_total' | 'both'
        self.calls = calls if calls is not None else []
        self._configured = configured

    def configured(self) -> bool:
        return self._configured

    def keyword_tool(self, keyword):
        self.calls.append(("keyword_tool", keyword))
        if self.fail in ("keyword_tool", "both"):
            raise NaverError("simulated", 500)
        k = searchad_keyword(keyword).lower()
        m = _TEST_KW.match(searchad_keyword(keyword))
        if m:
            n = int(m.group(1))
            pc = 100 * n
            mo = 50 * n
            return [
                row(searchad_keyword(keyword), pc, mo, "중간", 0.1 * n, 0.2 * n, 1),
                row(f"테스트연관{n}", 10 * n, 20 * n, "낮음"),
            ]
        entry = self.data.get(k) or self.data.get(keyword.lower())
        if not entry:
            return []
        return entry["keywordList"]

    def blog_total(self, keyword):
        self.calls.append(("blog_total", keyword))
        if self.fail in ("blog_total", "both"):
            raise NaverError("simulated", 500)
        m = _TEST_KW.match(searchad_keyword(keyword))
        if m:
            n = int(m.group(1))
            return 10000 * n
        entry = self.data.get(keyword.lower()) or self.data.get(searchad_keyword(keyword).lower())
        if not entry:
            return 0
        return entry["blogTotal"]
