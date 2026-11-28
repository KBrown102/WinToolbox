# -*- coding: utf-8 -*-
"""确认 list_processes 在后台线程跑时会不会把主线程饿住（GIL 停顿）。

主线程每 20ms 记一次间隔，同时后台线程跑一次 list_processes，最后报最大停顿。
"""

import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from modules import process_manager  # noqa: E402


def measure(fn, label):
    gaps = []
    done = threading.Event()

    def worker():
        fn()
        done.set()

    thread = threading.Thread(target=worker, daemon=True)
    start = time.perf_counter()
    thread.start()
    last = time.perf_counter()
    while not done.is_set() and time.perf_counter() - start < 30:
        time.sleep(0.02)
        now = time.perf_counter()
        gaps.append((now - last) * 1000)
        last = now
    thread.join(timeout=5)
    total = (time.perf_counter() - start) * 1000
    worst = max(gaps) if gaps else 0.0
    print("%-34s 总耗时 %6.0f ms | 主线程最长停顿 %6.1f ms" % (label, total, worst))


import psutil  # noqa: E402


def old_style():
    """改造前的写法：process_iter 的属性表里带 status。"""
    procs = list(psutil.process_iter(
        ["pid", "name", "username", "exe", "memory_info", "status", "create_time"]))
    for proc in procs:
        try:
            proc.cpu_percent(None)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    time.sleep(0.1)
    rows = []
    for proc in procs:
        try:
            info = proc.info
            rows.append({
                "pid": info["pid"],
                "name": info.get("name") or "?",
                "cpu": float(proc.cpu_percent(None)),
                "memory": int(info["memory_info"].rss) if info.get("memory_info") else 0,
                "status": info.get("status") or "",
                "user": info.get("username") or "",
                "exe": info.get("exe") or "",
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return rows


measure(lambda: process_manager.list_processes(with_cpu=True), "list_processes(with_cpu=True)")
measure(old_style, "旧写法（属性表带 status）")
