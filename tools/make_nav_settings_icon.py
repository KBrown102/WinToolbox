# -*- coding: utf-8 -*-
"""生成侧栏「设置」图标：64×64 深色圆角块 + 齿轮字形。

与 assets/icons 里其它 nav_*.png 保持同一规格（64x64 RGBA、深底、浅蓝字形）。
"""

import math
import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "icons", "nav_settings.png")

SCALE = 4
SIZE = 64 * SCALE
TILE = (30, 38, 68, 255)
GLYPH = (111, 147, 205, 255)


def draw_gear(draw, center, radius):
    cx, cy = center
    teeth = 8
    for index in range(teeth):
        angle = math.pi * 2 * index / teeth
        box_w = radius * 0.34
        box_h = radius * 0.62
        dx = math.sin(angle) * radius * 0.86
        dy = -math.cos(angle) * radius * 0.86
        draw.rounded_rectangle(
            [cx + dx - box_w, cy + dy - box_h, cx + dx + box_w, cy + dy + box_h],
            radius=int(radius * 0.12),
            fill=GLYPH,
        )
    draw.ellipse(
        [cx - radius, cy - radius, cx + radius, cy + radius],
        fill=GLYPH,
    )
    hole = radius * 0.42
    draw.ellipse(
        [cx - hole, cy - hole, cx + hole, cy + hole],
        fill=TILE,
    )


def main():
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        [3 * SCALE, 3 * SCALE, SIZE - 3 * SCALE, SIZE - 3 * SCALE],
        radius=13 * SCALE,
        fill=TILE,
    )
    draw_gear(draw, (SIZE / 2, SIZE / 2), 15 * SCALE)
    image = image.resize((64, 64), Image.LANCZOS)
    image.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
