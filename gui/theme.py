# -*- coding: utf-8 -*-
"""视觉主题：配色、字体、圆角玻璃质感绘制、窗口亚克力模糊。

设计说明：
    Tk 控件本身不支持半透明，因此"玻璃拟态"质感通过三层叠加实现：
        1. 窗口背景：深色纵向渐变 + 弥散光斑（PIL 绘制）
        2. 卡片：圆角矩形 + 高光描边 + 柔和投影，内部由同色实心容器填充，
           视觉上形成"半透明玻璃卡片"
        3. 窗口级亚克力模糊：调用 DWM/User32 的 SetWindowCompositionAttribute，
           并配合 -transparentcolor 让窗口四角透出系统模糊背景；
           系统未启用透明效果时自动退化为纯色玻璃，不影响任何功能。
"""

import ctypes
import os
import tkinter as tk
from ctypes import wintypes
from tkinter import ttk

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk

from modules import paths

FONT = "Microsoft YaHei UI"
RADIUS = 16
EDGE = 6
KEY_COLOR = "#01030a"

SCALE = 1.0


class C:
    """配色表（深色玻璃拟态 · 柔和版）。

    与旧版差异：强调色与状态色全面降饱和、整体低对比、边框更细更柔，
    保留深色玻璃骨架，去掉电光蓝/荧光绿等高冲击色，符合现代 UI 柔和美学。
    """

    BG = "#0b101c"
    BG_TOP = "#1a2238"
    BG_MID = "#0f1526"
    HEADER = "#161e30"
    NAV = "#121827"
    NAV_ITEM = "#1e2940"
    NAV_ITEM_HOVER = "#2b3b5e"
    CARD = "#1a2340"
    CARD_ALT = "#202c4a"
    CARD_DEEP = "#151e30"
    STATUS = "#151d2e"
    INPUT = "#131b2c"
    BUTTON = "#283349"
    BUTTON_HOVER = "#344565"
    ACCENT = "#5f8ce6"
    ACCENT_DARK = "#3f6fc4"
    ACCENT_LIGHT = "#7fa6ea"
    ACCENT_SOFT = "#243c66"
    TEXT = "#e9edf6"
    TEXT_DIM = "#9aa9c6"
    TEXT_MUTED = "#7685a3"
    OK = "#4ecfa2"
    WARN = "#f2c979"
    DANGER = "#e98ba0"
    BORDER = "#33435f"


def rgb(hex_color: str, alpha: int = 255):
    """十六进制颜色 -> RGBA 元组。"""
    value = hex_color.lstrip("#")
    return (
        int(value[0:2], 16),
        int(value[2:4], 16),
        int(value[4:6], 16),
        alpha,
    )


def px(value):
    """按屏幕 DPI 缩放像素值。"""
    return max(1, int(round(value * SCALE)))


def font(size=9, bold=False, italic=False):
    return (FONT, size, ("bold" if bold else "normal") if not italic else "italic")


# ---------------------------------------------------------------- DPI / 样式
def enable_dpi_awareness():
    """在创建 Tk 窗口前调用，避免系统位图拉伸导致发虚。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return True
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
            return True
        except Exception:  # noqa: BLE001
            return False


def init(root):
    """初始化 DPI 缩放与 ttk 主题。"""
    global SCALE
    try:
        dpi = float(root.winfo_fpixels("1i"))
        SCALE = max(1.0, min(2.0, dpi / 96.0))
    except Exception:  # noqa: BLE001
        SCALE = 1.0
    _init_style(root)


def _init_style(root):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(".", background=C.CARD, foreground=C.TEXT, font=font(9), focuscolor=C.ACCENT)
    style.configure("TFrame", background=C.CARD)
    style.configure("TLabel", background=C.CARD, foreground=C.TEXT)
    style.configure("Card.TLabel", background=C.CARD, foreground=C.TEXT)
    style.configure("Dim.TLabel", background=C.CARD, foreground=C.TEXT_DIM)
    style.configure("Head.TLabel", background=C.HEADER, foreground=C.TEXT, font=font(14, True))
    style.configure("Sub.TLabel", background=C.HEADER, foreground=C.TEXT_DIM, font=font(9))
    style.configure("Status.TLabel", background=C.STATUS, foreground=C.TEXT_DIM, font=font(9))
    style.configure("StatusStrong.TLabel", background=C.STATUS, foreground=C.TEXT, font=font(9, True))
    style.configure("Ok.TLabel", background=C.HEADER, foreground=C.OK, font=font(9, True))
    style.configure("Warn.TLabel", background=C.HEADER, foreground=C.WARN, font=font(9, True))

    style.configure(
        "TButton",
        background=C.BUTTON,
        foreground=C.TEXT,
        bordercolor=C.BORDER,
        lightcolor=C.BUTTON,
        darkcolor=C.BUTTON,
        focuscolor=C.BUTTON,
        relief="flat",
        padding=(px(12), px(5)),
    )
    style.map(
        "TButton",
        background=[("pressed", C.ACCENT_DARK), ("active", C.BUTTON_HOVER), ("disabled", C.CARD_DEEP)],
        foreground=[("disabled", C.TEXT_MUTED)],
        bordercolor=[("focus", C.ACCENT)],
    )
    style.configure(
        "Accent.TButton",
        background=C.ACCENT,
        foreground="#ffffff",
        bordercolor=C.ACCENT,
        lightcolor=C.ACCENT,
        darkcolor=C.ACCENT,
        focuscolor=C.ACCENT,
        relief="flat",
        padding=(px(12), px(5)),
    )
    style.map(
        "Accent.TButton",
        background=[("pressed", C.ACCENT_DARK), ("active", C.ACCENT_LIGHT)],
        foreground=[("disabled", C.TEXT_MUTED)],
    )

    style.configure(
        "TLabelframe",
        background=C.CARD,
        bordercolor=C.BORDER,
        lightcolor=C.CARD,
        darkcolor=C.CARD,
        relief="solid",
        borderwidth=1,
    )
    style.configure("TLabelframe.Label", background=C.CARD, foreground=C.ACCENT_LIGHT, font=font(9, True))

    style.configure(
        "TEntry",
        fieldbackground=C.INPUT,
        foreground=C.TEXT,
        insertcolor=C.TEXT,
        bordercolor=C.BORDER,
        lightcolor=C.BORDER,
        darkcolor=C.BORDER,
        padding=px(4),
    )
    style.map("TEntry", bordercolor=[("focus", C.ACCENT)], fieldbackground=[("disabled", C.CARD_DEEP)])

    style.configure(
        "TCombobox",
        fieldbackground=C.INPUT,
        background=C.BUTTON,
        foreground=C.TEXT,
        arrowcolor=C.TEXT_DIM,
        bordercolor=C.BORDER,
        lightcolor=C.BORDER,
        darkcolor=C.BORDER,
        padding=px(3),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", C.INPUT), ("disabled", C.CARD_DEEP)],
        foreground=[("disabled", C.TEXT_MUTED)],
        arrowcolor=[("active", C.ACCENT)],
    )
    root.option_add("*TCombobox*Listbox.background", C.INPUT)
    root.option_add("*TCombobox*Listbox.foreground", C.TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", C.ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

    style.configure(
        "TSpinbox",
        fieldbackground=C.INPUT,
        background=C.BUTTON,
        foreground=C.TEXT,
        arrowcolor=C.TEXT_DIM,
        bordercolor=C.BORDER,
        padding=px(3),
    )

    style.configure("TCheckbutton", background=C.CARD, foreground=C.TEXT, focuscolor=C.CARD)
    style.map(
        "TCheckbutton",
        background=[("active", C.CARD)],
        foreground=[("disabled", C.TEXT_MUTED)],
        indicatorcolor=[("selected", C.ACCENT), ("!selected", C.INPUT)],
    )
    style.configure("TRadiobutton", background=C.CARD, foreground=C.TEXT, focuscolor=C.CARD)
    style.map("TRadiobutton", background=[("active", C.CARD)], indicatorcolor=[("selected", C.ACCENT)])

    style.configure(
        "Treeview",
        background=C.CARD_DEEP,
        fieldbackground=C.CARD_DEEP,
        foreground=C.TEXT,
        bordercolor=C.BORDER,
        lightcolor=C.BORDER,
        darkcolor=C.BORDER,
        borderwidth=1,
        relief="flat",
        rowheight=px(26),
        font=font(9),
    )
    style.map(
        "Treeview",
        background=[("selected", C.ACCENT_DARK)],
        foreground=[("selected", "#ffffff")],
    )
    style.configure(
        "Treeview.Heading",
        background=C.HEADER,
        foreground=C.TEXT_DIM,
        relief="flat",
        padding=(px(6), px(5)),
        font=font(9, True),
    )
    style.map("Treeview.Heading", background=[("active", C.CARD_ALT)], foreground=[("active", C.TEXT)])

    style.configure(
        "TScrollbar",
        background=C.CARD_ALT,
        troughcolor=C.BG,
        bordercolor=C.BG,
        arrowcolor=C.TEXT_DIM,
        relief="flat",
    )
    style.map("TScrollbar", background=[("active", C.ACCENT)])

    style.configure(
        "TProgressbar",
        background=C.ACCENT,
        troughcolor=C.CARD_DEEP,
        bordercolor=C.CARD_DEEP,
        lightcolor=C.ACCENT,
        darkcolor=C.ACCENT,
        thickness=px(10),
    )


def style_listbox(listbox):
    """统一下拉/列表控件配色（tk 原生控件不走 ttk 样式）。"""
    listbox.configure(
        background=C.CARD_DEEP,
        foreground=C.TEXT,
        selectbackground=C.ACCENT_DARK,
        selectforeground="#ffffff",
        highlightthickness=1,
        highlightbackground=C.BORDER,
        highlightcolor=C.ACCENT,
        borderwidth=0,
        font=font(9),
        activestyle="none",
    )


def style_text(text_widget):
    text_widget.configure(
        background=C.CARD_DEEP,
        foreground=C.TEXT,
        insertbackground=C.TEXT,
        selectbackground=C.ACCENT_DARK,
        selectforeground="#ffffff",
        highlightthickness=1,
        highlightbackground=C.BORDER,
        highlightcolor=C.ACCENT,
        borderwidth=0,
        font=(FONT, 9),
        padx=px(8),
        pady=px(6),
    )


# ---------------------------------------------------------------- 圆角玻璃绘制
def rounded_image(
    size,
    radius=RADIUS,
    fill=None,
    gradient=None,
    border=None,
    border_width=1,
    highlight=True,
):
    """绘制圆角玻璃卡片图像。

    fill: 纯色十六进制；gradient: (top_hex, bottom_hex) 纵向渐变；
    border: 描边颜色；highlight: 是否加顶部高光。
    """
    width, height = max(1, size[0]), max(1, size[1])
    radius = max(1, min(radius, min(width, height) // 2))
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    if gradient:
        top, bottom = gradient
        for y in range(height):
            ratio = y / max(1, height - 1)
            color = tuple(
                int(rgb(top)[i] + (rgb(bottom)[i] - rgb(top)[i]) * ratio) for i in range(4)
            )
            ImageDraw.Draw(image).line([(0, y), (width, y)], fill=color)
        mask = Image.new("L", (width, height), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [0, 0, width - 1, height - 1], radius=radius, fill=255
        )
        image.putalpha(mask)
    else:
        ImageDraw.Draw(image).rounded_rectangle(
            [0, 0, width - 1, height - 1], radius=radius, fill=rgb(fill or C.CARD)
        )

    if highlight and height > 8:
        sheen = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        ImageDraw.Draw(sheen).rounded_rectangle(
            [0, 0, width - 1, height - 1],
            radius=radius,
            fill=(255, 255, 255, 16),
        )
        top_half = Image.new("L", (width, height), 0)
        ImageDraw.Draw(top_half).rectangle([0, 0, width, max(1, height // 3)], fill=255)
        image.alpha_composite(Image.composite(sheen, Image.new("RGBA", (width, height), (0, 0, 0, 0)), top_half))

    if border:
        ImageDraw.Draw(image).rounded_rectangle(
            [0, 0, width - 1, height - 1],
            radius=radius,
            outline=rgb(border),
            width=max(1, border_width),
        )
    return image


def ambient_background(size):
    """窗口底色：纵向渐变 + 两处弥散光斑，作为玻璃卡片的背景层。"""
    width, height = max(1, size[0]), max(1, size[1])
    image = Image.new("RGBA", (width, height), rgb(C.BG))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = tuple(
            int(rgb(C.BG_TOP)[i] + (rgb(C.BG_MID)[i] - rgb(C.BG_TOP)[i]) * ratio) for i in range(4)
        )
        draw.line([(0, y), (width, y)], fill=color)

    for center_x, center_y, radius, color in (
        (0.16, 0.04, 0.55, rgb(C.ACCENT, 58)),
        (0.92, 0.92, 0.5, rgb("#22d3ee", 34)),
    ):
        blob = int(min(width, height) * radius)
        layer = Image.new("RGBA", (blob, blob), (0, 0, 0, 0))
        ImageDraw.Draw(layer).ellipse([0, 0, blob - 1, blob - 1], fill=color)
        layer = layer.filter(ImageFilter.GaussianBlur(max(2, blob // 4)))
        image.alpha_composite(
            layer,
            (
                max(0, min(width - blob, int(width * center_x) - blob // 2)),
                max(0, min(height - blob, int(height * center_y) - blob // 2)),
            ),
        )
    return image


def tint(image, color_hex):
    """给白色描边图标着色。"""
    if image is None:
        return None
    red, green, blue, alpha = image.split()
    base = Image.merge("RGB", (red, green, blue))
    solid = Image.new("RGB", image.size, rgb(color_hex)[:3])
    colored = ImageChops.multiply(base, solid)
    return Image.merge("RGBA", (*colored.split(), alpha))


def load_asset(relative_path, size=None, tint_color=None):
    """读取随程序分发的图片资源。"""
    path = paths.resource_path(*relative_path.split("/"))
    if not os.path.isfile(path):
        return None
    try:
        image = Image.open(path).convert("RGBA")
    except Exception:  # noqa: BLE001
        return None
    if size:
        image = image.resize((size, size), Image.LANCZOS)
    if tint_color:
        image = tint(image, tint_color)
    return image


# ---------------------------------------------------------------- 亚克力模糊
class _AccentPolicy(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint),
        ("AnimationId", ctypes.c_int),
    ]


class _WinCompAttrData(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


ACCENT_ENABLE_BLURBEHIND = 3
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
WCA_ACCENT_POLICY = 19
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33


def _toplevel_handle(root):
    handle = ctypes.windll.user32.GetParent(root.winfo_id())
    return handle or root.winfo_id()


def enable_acrylic(root, tint_color=None):
    """启用窗口级亚克力模糊；返回是否成功下发。

    注意：Win10 1803+ 需系统开启"透明效果"，否则 DWM 会忽略该请求。
    """
    color = tint_color or C.BG
    red, green, blue, alpha = rgb(color, 190)
    gradient = (alpha << 24) | (blue << 16) | (green << 8) | red

    user32 = ctypes.windll.user32
    try:
        user32.SetWindowCompositionAttribute.argtypes = [wintypes.HWND, ctypes.c_void_p]
        user32.SetWindowCompositionAttribute.restype = wintypes.BOOL
    except Exception:  # noqa: BLE001
        return False

    handle = _toplevel_handle(root)
    ok = False
    for state, flags in ((ACCENT_ENABLE_ACRYLICBLURBEHIND, 2), (ACCENT_ENABLE_BLURBEHIND, 0)):
        policy = _AccentPolicy(state, flags, gradient, 0)
        data = _WinCompAttrData(
            WCA_ACCENT_POLICY, ctypes.cast(ctypes.pointer(policy), ctypes.c_void_p), ctypes.sizeof(policy)
        )
        try:
            if user32.SetWindowCompositionAttribute(handle, ctypes.byref(data)):
                ok = True
                break
        except Exception:  # noqa: BLE001
            break
    _enable_dark_titlebar(handle)
    _enable_round_corners(handle)
    return ok


def _enable_dark_titlebar(handle):
    try:
        value = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            handle,
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
    except Exception:  # noqa: BLE001
        pass


def _enable_round_corners(handle):
    try:
        value = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            handle,
            DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
    except Exception:  # noqa: BLE001
        pass


def enable_transparent_corners(root, enabled=True):
    """让窗口圆角区域透出系统模糊背景（亚克力启用时才生效）。"""
    if not enabled:
        return False
    try:
        root.attributes("-transparentcolor", KEY_COLOR)
        return True
    except tk.TclError:
        return False
