# -*- coding: utf-8 -*-
"""GUI 基础组件：后台任务调度、通用控件构造。"""

import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox

from gui import theme
from gui.theme import C
from gui.widgets import IconStore


class BaseTab(ttk.Frame):
    """所有功能页的基类。

    提供 run_async：在后台线程执行耗时任务，并把结果/进度安全地回传到主线程，
    避免界面卡死，也避免跨线程直接操作 Tk 控件。
    """

    def __init__(self, master, app=None):
        super().__init__(master, padding=theme.px(10))
        self.app = app
        self._busy = False
        self._after_ids = set()
        self.icons = getattr(app, "icons", None) or IconStore(self)

    # ------------------------------------------------------------ 生命周期
    def after(self, ms, func=None, *args):
        """登记定时回调，页面被销毁时统一取消，换外观重建不会留下野回调。"""
        tid = super().after(ms, func, *args)
        self._after_ids.add(tid)
        return tid

    def dispose(self):
        for tid in list(self._after_ids):
            try:
                self.after_cancel(tid)
            except tk.TclError:
                pass
        self._after_ids.clear()

    # ------------------------------------------------------------ 后台任务
    def run_async(self, func, on_success=None, on_error=None, on_progress=None):
        """在后台线程执行 func(progress_cb)。

        func 的签名必须是 func(progress_cb)，调用 progress_cb(payload) 可推送进度。
        """
        events = queue.Queue()

        def progress(payload):
            events.put(("progress", payload))

        def worker():
            try:
                result = func(progress)
            except Exception as exc:  # noqa: BLE001
                events.put(("error", exc))
            else:
                events.put(("ok", result))

        threading.Thread(target=worker, daemon=True).start()

        def poll():
            while True:
                try:
                    status, payload = events.get_nowait()
                except queue.Empty:
                    break
                if status == "progress":
                    if on_progress:
                        on_progress(payload)
                elif status == "ok":
                    if on_success:
                        on_success(payload)
                    return
                else:
                    if on_error:
                        on_error(payload)
                    else:
                        messagebox.showerror("操作失败", str(payload), parent=self)
                    return
            self.after(80, poll)

        self.after(60, poll)

    # ------------------------------------------------------------ 通用控件
    @staticmethod
    def make_tree(
        parent,
        columns,
        widths=None,
        height=12,
        selectmode="browse",
        with_icon=False,
        icon_width=36,
    ):
        """创建带滚动条与深色玻璃配色的表格，返回 (容器 Frame, Treeview)。

        with_icon=True 时启用树形首列用于显示图标。
        """
        frame = ttk.Frame(parent)
        tree = ttk.Treeview(
            frame,
            columns=columns,
            show="tree headings" if with_icon else "headings",
            height=height,
            selectmode=selectmode,
        )
        if with_icon:
            tree.heading("#0", text="")
            tree.column("#0", width=theme.px(icon_width), anchor="center", stretch=False)
        for index, column in enumerate(columns):
            tree.heading(column, text=column)
            width = widths[index] if widths and index < len(widths) else 120
            tree.column(column, width=theme.px(width), anchor="w", stretch=False)
        vbar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        hbar = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vbar.grid(row=0, column=1, sticky="ns")
        hbar.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        tree.tag_configure("dim", foreground=C.TEXT_MUTED)
        tree.tag_configure("danger", foreground=C.DANGER)
        tree.tag_configure("ok", foreground=C.OK)
        return frame, tree

    @staticmethod
    def make_log(parent, height=8):
        """创建只读深色日志框。"""
        frame = ttk.Frame(parent)
        text = tk.Text(frame, height=height, wrap="none", state="disabled")
        theme.style_text(text)
        vbar = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=vbar.set)
        text.grid(row=0, column=0, sticky="nsew")
        vbar.grid(row=0, column=1, sticky="ns")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        return frame, text

    @staticmethod
    def log(text_widget, message):
        """向日志框追加一行。"""
        text_widget.configure(state="normal")
        text_widget.insert("end", message + "\n")
        text_widget.see("end")
        text_widget.configure(state="disabled")

    @staticmethod
    def clear_log(text_widget):
        text_widget.configure(state="normal")
        text_widget.delete("1.0", "end")
        text_widget.configure(state="disabled")

    # ------------------------------------------------------------ 忙碌状态
    def set_busy(self, busy, buttons=()):
        self._busy = bool(busy)
        state = "disabled" if busy else "normal"
        for button in buttons:
            try:
                button.configure(state=state)
            except tk.TclError:
                pass

    # ------------------------------------------------------------ 便捷方法
    def insert_row(self, tree, iid, values, icon=None, tags=()):
        """统一插入表格行（可选图标）。"""
        if icon is None:
            tree.insert("", "end", iid=iid, values=values, tags=tags)
        else:
            tree.insert("", "end", iid=iid, image=icon, values=values, tags=tags)

    def notify(self, message, title="提示"):
        messagebox.showinfo(title, message, parent=self)
