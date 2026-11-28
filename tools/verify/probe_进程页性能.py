# -*- coding: utf-8 -*-
"""进程页主线程耗时探针：把「填充列表 / 输入筛选 / 重新排序」三段的耗时打出来。

用法：python tools\\verify\\probe_进程页性能.py [进程数]
"""

import os
import sys
import time
import tkinter as tk
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import tab_process   # noqa: E402
from gui import theme         # noqa: E402


class DummyApp(object):
    def __init__(self):
        self.statuses = []

    def set_status(self, text):
        self.statuses.append(text)


def fake_rows(count):
    rows = []
    for index in range(count):
        color = (index * 7 % 255, index * 13 % 255, index * 29 % 255, 255)
        rows.append({
            "pid": 1000 + index,
            "name": "svc_%03d.exe" % (index % 120),
            "cpu": float(index % 47) / 3.0,
            "memory": (index * 3_300_000) % (900 * 1024 * 1024),
            "status": "running",
            "user": "DESKTOP\\Administrator",
            "exe": r"C:\Program Files\Demo\bin\svc_%03d.exe" % (index % 120),
            "create_time": 0.0,
            "protected": index % 40 == 0,
            "icon": Image.new("RGBA", (16, 16), color),
        })
    return rows


count = int(sys.argv[1]) if len(sys.argv) > 1 else 330

root = tk.Tk()
root.geometry("1180x760")
theme.init(root)
tab = tab_process.ProcessTab(root, app=DummyApp())
root.update()
tab.all_rows = fake_rows(count)

marks = {}

t0 = time.perf_counter()
tab.apply_filter()
root.update()
marks["首次填充（图标转 PhotoImage + 插行）"] = time.perf_counter() - t0

t0 = time.perf_counter()
tab.apply_filter()
root.update()
marks["同样数据再刷一次（现逻辑会删光重建）"] = time.perf_counter() - t0

t0 = time.perf_counter()
for text in ("s", "sv", "svc", "svc_0", "svc_01"):
    tab.var_filter.set(text)
    root.update()
marks["输入筛选 5 个字符（每字符一次重建）"] = time.perf_counter() - t0

t0 = time.perf_counter()
for value in ("CPU 占用", "进程名", "PID", "内存占用"):
    tab.var_sort.set(value)
    tab.apply_filter()
    root.update()
marks["切换排序 4 次"] = time.perf_counter() - t0

print("进程数 = %d" % count)
for name, seconds in marks.items():
    print("  %-46s %7.1f ms" % (name, seconds * 1000))
root.destroy()
