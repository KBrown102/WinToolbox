# -*- coding: utf-8 -*-
"""整机验证：真实主窗口里切到「进程管理」页，看行数、耗时和抖不抖。

用法：python tools\\verify\\probe_进程页整机.py
"""

import os
import sys
import time
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import main_window  # noqa: E402

# 托盘与后台组件在验证脚本里不需要，跳过，免得脚本退出时被托盘线程拽住
main_window.MainWindow._start_tray = lambda self: None
main_window.MainWindow._start_components = lambda self: None

root = tk.Tk()
window = main_window.MainWindow(root)
root.update()

gaps = []
last = [time.perf_counter()]


def watch():
    now = time.perf_counter()
    gaps.append((now - last[0]) * 1000)
    last[0] = now
    root.after(20, watch)


start = time.perf_counter()
window.select("process")
first = [None]
full = [None]
second = {}
phase = ["first"]


def poll():
    now = time.perf_counter()
    tab = window.tab_process
    count = len(tab.tree.get_children())
    if phase[0] == "first":
        if count and first[0] is None:
            first[0] = (now - start) * 1000
        if tab.all_rows and count >= len(tab.all_rows) and full[0] is None:
            full[0] = (now - start) * 1000
            # 切到别的页再切回来，量第二次进入的耗时
            phase[0] = "back"
            second["leave"] = now
            window.select("memory")
            root.after(50, go_back)
            return
    if now - start > 15:
        root.after(0, root.destroy)
        return
    root.after(20, poll)


def go_back():
    now = time.perf_counter()
    window.select("process")
    count = len(window.tab_process.tree.get_children())
    second["ms"] = (time.perf_counter() - now) * 1000
    second["rows"] = count
    root.after(0, root.destroy)


watch()
root.after(20, poll)
root.mainloop()

print("整机切页：第一行 %.0f ms，全部行 %.0f ms，最长停顿 %.1f ms"
      % (first[0] or -1, full[0] or -1, max(gaps) if gaps else -1))
print("切走再切回：%.1f ms（表内 %d 行）" % (second.get("ms", -1), second.get("rows", 0)))
rows = window.tab_process.all_rows
busy = sorted((r for r in rows if r["cpu"] > 0), key=lambda r: r["cpu"], reverse=True)
print("进程行数 %d，CPU 非零 %d 行，最高 %s"
      % (len(rows), len(busy),
         ("%.1f%% %s" % (busy[0]["cpu"], busy[0]["name"])) if busy else "无"))
