# -*- coding: utf-8 -*-
"""对进程页首次填充做 cProfile，看时间到底花在哪。"""

import cProfile
import io
import os
import pstats
import sys
import tkinter as tk
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import tab_process, theme   # noqa: E402

COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 330


class DummyApp(object):
    def set_status(self, text):
        pass


def fake_rows(count):
    rows = []
    for index in range(count):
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
            "icon": Image.new("RGBA", (16, 16), (index % 255, 90, 40, 255)),
        })
    return rows


root = tk.Tk()
root.geometry("1180x760")
theme.init(root)
tab = tab_process.ProcessTab(root, app=DummyApp())
root.update()
tab.all_rows = fake_rows(COUNT)

profiler = cProfile.Profile()
profiler.enable()
tab.apply_filter()
root.update()
profiler.disable()

stream = io.StringIO()
stats = pstats.Stats(profiler, stream=stream).sort_stats("cumulative")
stats.print_stats(18)
text = stream.getvalue()
for line in text.splitlines():
    if line.strip():
        print(line)
root.destroy()
