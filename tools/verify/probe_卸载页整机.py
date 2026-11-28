# -*- coding: utf-8 -*-
"""整机测速：真实主窗口里切到「应用卸载」页，以及切走再切回。"""

import os
import sys
import time
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import main_window  # noqa: E402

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
window.select("uninstall")
first = [None]
full = [None]
second = {}
phase = ["first"]


def poll():
    now = time.perf_counter()
    tab = window.tab_uninstall
    count = len(tab.tree.get_children())
    if phase[0] == "first":
        if count and first[0] is None:
            first[0] = (now - start) * 1000
        if tab.all_apps and count >= len(tab.all_apps) and full[0] is None:
            full[0] = (now - start) * 1000
            phase[0] = "back"
            window.select("memory")
            root.after(50, go_back)
            return
    if now - start > 20:
        root.after(0, root.destroy)
        return
    root.after(20, poll)


def go_back():
    now = time.perf_counter()
    window.select("uninstall")
    second["ms"] = (time.perf_counter() - now) * 1000
    second["rows"] = len(window.tab_uninstall.tree.get_children())
    root.after(0, root.destroy)


watch()
root.after(20, poll)
root.mainloop()

print("整机切页：第一行 %.0f ms，全部行 %.0f ms，最长停顿 %.1f ms"
      % (first[0] or -1, full[0] or -1, max(gaps) if gaps else -1))
print("切走再切回：%.1f ms（表内 %d 行）" % (second.get("ms", -1), second.get("rows", 0)))
print("程序条数 %d" % len(window.tab_uninstall.all_apps))
