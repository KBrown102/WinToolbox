# -*- coding: utf-8 -*-
"""进程页切换场景实测：模拟真实切页（refresh → 行出现），记录总时长与主线程停顿。"""

import os
import sys
import time
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import tab_process, theme   # noqa: E402
from modules import icon_extract   # noqa: E402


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
tab = tab_process.ProcessTab(root, app=app)
tab.pack(fill="both", expand=True)
root.update()
build_ms = (time.perf_counter() - t0) * 1000

first_rows_at = [None]
full_rows_at = [None]
gaps = []
last = [time.perf_counter()]


def watch():
    now = time.perf_counter()
    gaps.append((now - last[0]) * 1000)
    last[0] = now
    count = len(tab.tree.get_children())
    if count and first_rows_at[0] is None:
        first_rows_at[0] = (now - t0) * 1000
    if tab.all_rows and count >= len(tab.all_rows) and full_rows_at[0] is None:
        full_rows_at[0] = (now - t0) * 1000
    if now - t0 < 12:
        root.after(20, watch)
    else:
        root.after(0, root.destroy)


stem = os.path.join(ROOT, "dist", "WinToolbox.exe")
icon_time = None
if os.path.isfile(stem):
    icon_extract.clear_cache()
    start = time.perf_counter()
    icon_extract.extract_exe_icon(stem, 16)
    icon_time = (time.perf_counter() - start) * 1000

root.after(20, watch)
tab.on_show()   # 模拟用户点到「进程管理」页
root.mainloop()

print("页面构造 + 首次绘制          %6.0f ms" % build_ms)
if first_rows_at[0]:
    print("第一行出现在表里              %6.0f ms" % first_rows_at[0])
if full_rows_at[0]:
    print("全部行到位                    %6.0f ms" % full_rows_at[0])
print("主线程最长停顿                %6.1f ms" % (max(gaps) if gaps else 0))
print("行数                          %6d" % len(tab.all_rows))
print("单次 exe 图标提取（冷缓存）    %s" % ("%.1f ms" % icon_time if icon_time else "跳过"))
print("图标缓存条数                  %6d" % icon_extract.cache_size())
