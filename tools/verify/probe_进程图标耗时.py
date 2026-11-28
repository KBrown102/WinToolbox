# -*- coding: utf-8 -*-
"""量一下进程页图标这一步到底多贵：逐个计时 + 去重后计时。"""

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import psutil  # noqa: E402
from modules import icon_extract  # noqa: E402

procs = list(psutil.process_iter(["pid", "exe"]))
exes = []
for proc in procs:
    try:
        exe = proc.info.get("exe") or ""
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        continue
    if exe and os.path.isfile(exe):
        exes.append(exe)

unique = sorted(set(os.path.normcase(p) for p in exes))
print("进程 %d 个，去重后 %d 个 exe" % (len(exes), len(unique)))

icon_extract.clear_cache()
per = []
start = time.perf_counter()
for exe in unique:
    t = time.perf_counter()
    icon_extract.extract_exe_icon(exe, 16)
    per.append(((time.perf_counter() - t) * 1000, exe))
total = (time.perf_counter() - start) * 1000
per.sort(reverse=True)
print("全部去重 exe 取值耗时 %.0f ms，均 %.1f ms，最慢 5 个：" % (total, total / max(1, len(per))))
for ms, exe in per[:5]:
    print("  %7.1f ms  %s" % (ms, exe))
