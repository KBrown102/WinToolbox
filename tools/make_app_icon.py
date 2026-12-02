# -*- coding: utf-8 -*-
"""生成透明底的应用图标（png + ico）。

工具箱造型：白色箱体 + 主色提手与锁扣，背景透明，不带方块底色。
运行：python tools\\make_app_icon.py
"""

import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PNG = os.path.join(ROOT, "assets", "app_256.png")
OUT_ICO = os.path.join(ROOT, "assets", "app.ico")

SIZE = 512
BODY = (236, 242, 250, 255)
BODY_EDGE = (44, 59, 87, 255)
ACCENT = (111, 147, 205, 255)
ACCENT_DEEP = (86, 122, 180, 255)


def _rounded(draw, box, radius, fill=None, outline=None, width=1):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def build():
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    # 提手：先画主色圆角框，箱体盖住下半截，只剩上面的弧
    _rounded(draw, (152, 108, 360, 236), 44, fill=None, outline=ACCENT, width=18)
    # 提手内圈再压一道深色，避免和主色糊成一片
    _rounded(draw, (170, 126, 342, 220), 32, fill=None, outline=ACCENT_DEEP, width=4)

    # 箱体
    _rounded(draw, (92, 208, 420, 404), 46, fill=BODY)
    _rounded(draw, (92, 208, 420, 404), 46, fill=None, outline=BODY_EDGE, width=7)

    # 顶部浅淡分隔，做出盖子的意思
    draw.rounded_rectangle((112, 246, 400, 252), radius=3, fill=(196, 210, 232, 255))

    # 锁扣
    _rounded(draw, (226, 196, 286, 262), 14, fill=ACCENT)
    _rounded(draw, (238, 218, 274, 240), 8, fill=(247, 250, 255, 255))

    # 抽屉线
    draw.rounded_rectangle((150, 316, 362, 328), radius=6, fill=ACCENT_DEEP)

    # 比例上的收缩：让四周留一点透明边，小尺寸下更好认
    return image.crop((40, 60, 472, 452)).resize((SIZE, SIZE), Image.LANCZOS)


def main():
    image = build()
    image.resize((256, 256), Image.LANCZOS).save(OUT_PNG)
    image.save(
        OUT_ICO,
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)],
    )
    print("已生成", OUT_PNG)
    print("已生成", OUT_ICO)


if __name__ == "__main__":
    main()
