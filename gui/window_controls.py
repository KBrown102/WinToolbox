# -*- coding: utf-8 -*-
"""自绘窗口控制按钮：最小化 / 最大化(还原) / 关闭。

无边框窗口没有系统标题栏按钮，这里用 Canvas 绘制三个仿 Windows 风格按钮：
    - 常态：与标题栏同色的透明底 + 次要色线条图标；
    - 悬停：圆角浅色底 + 高亮线条，关闭按钮悬停时转为红底白叉。
"""

import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

from gui import theme
from gui.theme import C

BUTTON_W = 44
BUTTON_H = 32
CLOSE_HOVER = "#e81123"


class WindowButton(tk.Canvas):
    """单个窗口控制按钮。"""

    def __init__(self, master, kind, command, bg_color):
        super().__init__(
            master,
            width=theme.px(BUTTON_W),
            height=theme.px(BUTTON_H),
            highlightthickness=0,
            bd=0,
            bg=bg_color,
            cursor="hand2",
        )
        self._kind = kind
        self._command = command
        self._bg = bg_color
        self._hover = False
        self._photo = None
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self._render()

    def set_kind(self, kind):
        if kind != self._kind:
            self._kind = kind
            self._render()

    # ---------------------------------------------------------- 交互
    def _on_enter(self, _event):
        self._hover = True
        self._render()

    def _on_leave(self, _event):
        self._hover = False
        self._render()

    def _on_click(self, _event):
        if callable(self._command):
            self._command()

    # ---------------------------------------------------------- 绘制
    def _render(self):
        width = theme.px(BUTTON_W)
        height = theme.px(BUTTON_H)
        close = self._kind == "close"
        if self._hover:
            fill = CLOSE_HOVER if close else C.NAV_ITEM_HOVER
            stroke = "#ffffff" if close else C.TEXT
        else:
            fill = None
            stroke = C.TEXT_DIM

        image = Image.new("RGBA", (width, height), theme.rgb(self._bg))
        draw = ImageDraw.Draw(image)
        if fill:
            draw.rounded_rectangle(
                [0, 0, width - 1, height - 1], radius=theme.px(7), fill=theme.rgb(fill)
            )

        color = theme.rgb(stroke)
        line = max(1, theme.px(1))
        cx, cy = width // 2, height // 2
        gap = theme.px(5)
        pad = theme.px(2)

        if self._kind == "minimize":
            draw.line([(cx - gap, cy), (cx + gap, cy)], fill=color, width=line)
        elif self._kind == "maximize":
            draw.rectangle(
                [cx - gap, cy - gap, cx + gap, cy + gap], outline=color, width=line
            )
        elif self._kind == "restore":
            draw.rectangle(
                [cx - gap, cy - gap + pad, cx + gap - pad, cy + gap],
                outline=color,
                width=line,
            )
            draw.line(
                [(cx - gap + pad, cy - gap), (cx + gap, cy - gap)], fill=color, width=line
            )
            draw.line(
                [(cx + gap, cy - gap), (cx + gap, cy + gap - pad)], fill=color, width=line
            )
        else:
            draw.line([(cx - gap, cy - gap), (cx + gap, cy + gap)], fill=color, width=line)
            draw.line([(cx - gap, cy + gap), (cx + gap, cy - gap)], fill=color, width=line)

        self._photo = ImageTk.PhotoImage(image, master=self)
        self.delete("all")
        self.create_image(0, 0, image=self._photo, anchor="nw")


class WindowControls(tk.Frame):
    """最小化 / 最大化 / 关闭 三按钮组合。"""

    def __init__(self, master, bg_color, on_minimize, on_toggle, on_close):
        super().__init__(master, bg=bg_color)
        self._bg = bg_color
        self.minimize_button = WindowButton(self, "minimize", on_minimize, bg_color)
        self.maximize_button = WindowButton(self, "maximize", on_toggle, bg_color)
        self.close_button = WindowButton(self, "close", on_close, bg_color)
        self.minimize_button.pack(side="left")
        self.maximize_button.pack(side="left")
        self.close_button.pack(side="left")

    def set_maximized(self, maximized):
        self.maximize_button.set_kind("restore" if maximized else "maximize")
