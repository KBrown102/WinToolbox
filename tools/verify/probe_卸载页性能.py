# -*- coding: utf-8 -*-
"""应用卸载页现状测速：建页、列表出现、全部行、主线程停顿。"""

import os
import sys
import time
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import tab_uninstall, theme   # noqa: E402


class ProbeApp(object):
    def __init__(self):
        self.status = ""

    def set_status(self, text):
        self.status = text


root = tk.Tk()
root.geometry("1180x760")
theme.init(root)
app = ProbeApp()

t0 = time.perf_counter()
tab = tab_uninstall.UninstallTab(root, app=app)
tab.pack(fill="both", expand=True)
root.update()
build_ms = (time.perf_counter() - t0) * 1000

first = [None]
full = [None]
gaps = []
last = [time.perf_counter()]


def watch():
    now = time.perf_counter()
    gaps.append((now - last[0]) * 1000)
    last[0] = now
    count = len(tab.tree.get_children())
    if count and first[0] is None:
        first[0] = (now - t0) * 1000
    if tab.all_apps and count >= len(tab.all_apps) and full[0] is None:
        full[0] = (now - t0) * 1000
    if now - t0 < 12:
        root.after(20, watch)
    else:
        root.after(0, root.destroy)


root.after(20, watch)
tab.on_show()   # 模拟用户点到「应用卸载」页
root.mainloop()

print("页面构造 + 首次绘制       %6.0f ms" % build_ms)
print("第一行出现在表里           %6.0f ms" % (first[0] or -1))
print("全部行到位                 %6.0f ms" % (full[0] or -1))
print("主线程最长停顿             %6.1f ms" % (max(gaps) if gaps else 0))
print("程序条数                   %6d" % len(tab.all_apps))
