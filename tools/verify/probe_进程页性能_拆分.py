# -*- coding: utf-8 -*-
"""把进程页首次填充拆开计时：图标转 PhotoImage 与 Treeview 插行各占多少。

用法：python tools\\verify\\probe_进程页性能_拆分.py [进程数]
"""

import os
import sys
import time
import tkinter as tk
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import theme
from gui.base import BaseTab
from gui.widgets import IconStore
from modules import common

count = int(sys.argv[1]) if len(sys.argv) > 1 else 330

root = tk.Tk()
root.geometry("1180x760")
theme.init(root)
icons = IconStore(root, size=16)
frame, tree = BaseTab.make_tree(root, ("PID", "名", "CPU", "内存", "占比", "状态", "用户", "路径"),
                                widths=(80, 220, 80, 110, 90, 90, 200, 420), height=18,
                                with_icon=True)
frame.pack(fill="both", expand=True)
root.update()

images = [Image.new("RGBA", (16, 16), (i % 255, (i * 3) % 255, (i * 7) % 255, 255))
          for i in range(count)]

t0 = time.perf_counter()
photos = [icons.from_pil(("proc", 1000 + i), images[i]) for i in range(count)]
root.update()
convert_ms = (time.perf_counter() - t0) * 1000

t0 = time.perf_counter()
for i in range(count):
    tree.insert("", "end", iid=str(1000 + i), values=(1000 + i, "svc", "1.0%",
                common.format_bytes(1), "", "running", "user", r"C:\x.exe"))
root.update()
insert_ms = (time.perf_counter() - t0) * 1000

t0 = time.perf_counter()
for child in tree.get_children():
    tree.item(child, image=photos[int(child) - 1000])
root.update()
apply_image_ms = (time.perf_counter() - t0) * 1000

t0 = time.perf_counter()
tree.delete(*tree.get_children())
root.update()
delete_ms = (time.perf_counter() - t0) * 1000

t0 = time.perf_counter()
for i in range(count):
    tree.insert("", "end", iid=str(1000 + i),
                image=photos[i],
                values=(1000 + i, "svc", "1.0%", common.format_bytes(1), "",
                        "running", "user", r"C:\x.exe"))
root.update()
insert_with_image_ms = (time.perf_counter() - t0) * 1000

print("进程数 = %d" % count)
print("  图标转 PhotoImage      %7.1f ms" % convert_ms)
print("  纯插行（无图标）        %7.1f ms" % insert_ms)
print("  给已有行补图标          %7.1f ms" % apply_image_ms)
print("  delete 全部             %7.1f ms" % delete_ms)
print("  插行并带图标            %7.1f ms" % insert_with_image_ms)
root.destroy()
