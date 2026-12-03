# -*- coding: utf-8 -*-
"""文件粉碎的独立小窗口。

两个入口共用这一份界面：
- 资源管理器右键（`WildCodeToolbox.exe --shred "%1"`）→ 独立进程，只开这一个窗口；
- 主窗口托盘菜单「文件粉碎…」→ 在主窗口上开一个 Toplevel。

界面本体还是 gui.tab_shredder.ShredderTab，只是给它一个能写状态栏的宿主。
"""

import tkinter as tk
from tkinter import ttk

from gui import theme
from gui.theme import C
from gui.tab_shredder import ShredderTab
from modules import appinfo


class _Host(object):
    """ShredderTab 只认 app.set_status，这里凑一个最小宿主出来。"""

    def __init__(self, window):
        self.window = window
        self.icons = None

    def set_status(self, text):
        self.window.set_status(text)


class ShredWindow(object):
    def __init__(self, root, paths=()):
        self.root = root
        self.paths = list(paths)
        self.status_var = tk.StringVar(value="就绪 · 加入文件后先查占用，确认不再需要再粉碎")

        root.title("文件粉碎 · %s" % appinfo.APP_VERSION)
        root.configure(bg=C.BG)
        self._center(root, 900, 760); root.minsize(820, 640)

        header = tk.Frame(root, bg=C.HEADER)
        header.pack(fill="x")
        tk.Label(header, text="文件粉碎", bg=C.HEADER, fg=C.TEXT,
                 font=(theme.FONT, 14, "bold"), bd=0).pack(anchor="w", padx=16, pady=(12, 0))
        tk.Label(header, text="查占用 / 解除占用 / 随机覆写删除", bg=C.HEADER, fg=C.TEXT_DIM,
                 font=theme.font(9), bd=0).pack(anchor="w", padx=16, pady=(2, 12))

        body = ttk.Frame(root, padding=10)
        body.pack(fill="both", expand=True)
        self.tab = ShredderTab(body, _Host(self))
        self.tab.pack(fill="both", expand=True)

        bar = tk.Frame(root, bg=C.CARD)
        bar.pack(fill="x")
        tk.Label(bar, textvariable=self.status_var, bg=C.CARD, fg=C.TEXT_MUTED,
                 font=theme.font(9), bd=0, anchor="w").pack(fill="x", padx=14, pady=8)

        if self.paths:
            added = self.tab._add(self.paths)
            self.set_status("已加入 %d 个目标" % added if added
                            else "右键传来的目标已经在列表里了")

        root.bind("<Escape>", lambda _event: root.destroy())

    @staticmethod
    def _center(root, width, height):
        root.update_idletasks()
        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 3)
        try:
            root.geometry("%dx%d+%d+%d" % (width, height, x, y))
        except tk.TclError:
            pass

    def set_status(self, text):
        try:
            self.status_var.set(text)
        except tk.TclError:
            pass


def open_window(master=None, paths=()):
    """在主窗口上开一个粉碎窗口（Toplevel）。"""
    top = tk.Toplevel(master) if master is not None else tk.Toplevel()
    ShredWindow(top, paths)
    top.transient(master)
    top.focus_force()
    return top


def run(paths=()):
    """独立进程：右键调用的就是这条路。"""
    try:
        from tkinterdnd2 import TkinterDnD
        root = TkinterDnD.Tk()
    except Exception:  # noqa: BLE001
        root = tk.Tk()
    root.withdraw()
    theme.init(root)
    root.deiconify()
    ShredWindow(root, paths)
    root.mainloop()
    return 0
