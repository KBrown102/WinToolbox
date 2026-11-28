"""拆开 list_processes 的成本：status / username / exe / cpu 各自占多少。"""

import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
import psutil


def variants():
    yield "全部（现状）", ["pid", "name", "username", "exe", "memory_info", "status", "create_time"]
    yield "去掉 status", ["pid", "name", "username", "exe", "memory_info", "create_time"]
    yield "去掉 status+username", ["pid", "name", "exe", "memory_info", "create_time"]
    yield "只要 pid+name+memory", ["pid", "name", "memory_info", "create_time"]


for label, attrs in variants():
    t = time.perf_counter()
    procs = list(psutil.process_iter(attrs))
    enum = (time.perf_counter() - t) * 1000
    for proc in procs:
        try:
            proc.cpu_percent(None)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    time.sleep(0.1)
    t = time.perf_counter()
    ok = 0
    for proc in procs:
        try:
            proc.cpu_percent(None)
            ok += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    cpu = (time.perf_counter() - t) * 1000
    print("%-24s 枚举 %6.0f ms | 取 CPU %5.0f ms | 共 %d 条" % (label, enum, cpu, ok))
    del procs
