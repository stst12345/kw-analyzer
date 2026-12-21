#!/usr/bin/env python3
"""🔍 키워드 황금비율 판독기 — og-image.png (1200×630) 생성."""
from __future__ import annotations

import pathlib
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "public" / "og-image.png"
FONT = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"
MONO = "/usr/share/fonts/pickle-hwp/NotoSansMonoCJKkr-Regular.ttf"


def font(size: int, mono: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(MONO if mono else FONT, size)


def main() -> None:
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), "#0b5d7a")
    d = ImageDraw.Draw(img)
    c0, c1, c2 = (0x08, 0x3B, 0x57), (0x0B, 0x6E, 0x8A), (0x0F, 0x9D, 0x6A)
    for y in range(H):
        for x in range(0, W, 8):
            tx = (x / W) * 0.62 + (y / H) * 0.38
            if tx < 0.55:
                k = tx / 0.55
                r = int(c0[0] + (c1[0] - c0[0]) * k)
                g = int(c0[1] + (c1[1] - c0[1]) * k)
                b = int(c0[2] + (c1[2] - c0[2]) * k)
            else:
                k = (tx - 0.55) / 0.45
                r = int(c1[0] + (c2[0] - c1[0]) * k)
                g = int(c1[1] + (c2[1] - c1[1]) * k)
                b = int(c1[2] + (c2[2] - c1[2]) * k)
            d.rectangle([x, y, x + 8, y], fill=(r, g, b))

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse([W - 300, -170, W + 180, 310], fill=(255, 255, 255, 24))
    od.ellipse([-180, H - 240, 240, H + 150], fill=(255, 255, 255, 18))
    # 결과 카드 패널
    od.rounded_rectangle([640, 118, 1136, 512], radius=34, fill=(255, 255, 255, 236))
    od.rounded_rectangle([664, 146, 1112, 214], radius=18, fill=(0xE3, 0xF2, 0xF8, 255))
    od.rounded_rectangle([664, 404, 1112, 480], radius=18, fill=(0xFF, 0xF4, 0xDC, 255))
    img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
    d = ImageDraw.Draw(img)

    # 왼쪽 타이틀
    d.text((60, 66), "무료 틈새 키워드 도구 · kw.1yeol.com", font=font(26), fill="#b9ecff")
    d.text((56, 118), "키워드 황금비율", font=font(74), fill="#ffffff")
    d.text((56, 206), "판독기", font=font(74), fill="#ffd76a")
    d.text((60, 318), "월검색량 ÷ 블로그 문서수", font=font(34), fill="#ffffff")
    d.text((60, 372), "1초 만에 황금비율·포화도 등급(S~D)", font=font(27), fill="#d8f4ff")
    d.text((60, 414), "연관 키워드 TOP 10까지 한 번에", font=font(27), fill="#d8f4ff")

    chips = ["PC·모바일 월검색량", "블로그 문서수", "틈새 TOP 5 보드"]
    x = 60
    for c in chips:
        tw = d.textlength(c, font=font(22))
        d.rounded_rectangle([x, 486, x + tw + 38, 536], radius=25, fill=(255, 255, 255), outline=(255, 255, 255))
        d.text((x + 19, 496), c, font=font(22), fill="#0b5d7a")
        x += tw + 50

    d.text((60, 574), "kw.1yeol.com", font=font(30), fill="#ffd76a")

    # 오른쪽 카드 (판독 결과 목업 — 2026-12-21 실측값)
    d.text((688, 172), "중도상환수수료계산기", font=font(26), fill="#10303f")
    d.rounded_rectangle([974, 158, 1090, 204], radius=14, fill="#0f9d58")
    d.text((1032, 181), "S 등급", font=font(22), fill="#ffffff", anchor="mm")
    d.text((688, 230), "황금비율", font=font(24), fill="#5a7383")
    d.text((684, 258), "0.271", font=font(84, mono=True), fill="#0b5d7a")
    # 등급 미터
    segs = [("S", 1.6, "#0f9d58"), ("A", 1.2, "#2f80ed"), ("B", 0.9, "#c98a00"), ("C", 0.7, "#e2582b"), ("D", 0.9, "#cf3d3d")]
    total = sum(s[1] for s in segs)
    mx, my, mw, mh = 688, 356, 400, 26
    cx = mx
    for name, wgt, col in segs:
        sw = mw * wgt / total
        d.rounded_rectangle([cx, my, cx + sw - 6, my + mh], radius=8, fill=col)
        d.text((cx + (sw - 6) / 2, my + mh / 2), name, font=font(17), fill="#ffffff", anchor="mm")
        cx += sw
    d.text((688, 420), "월검색량 11,340회 · 블로그 문서 41,881건", font=font(23), fill="#7a5200")
    d.text((688, 452), "초틈새 블루오션 — 지금 잡으면 상위 노출!", font=font(21), fill="#7a5200")

    img.save(OUT, "PNG", optimize=True)
    print("wrote", OUT.relative_to(ROOT), img.size)


if __name__ == "__main__":
    main()
