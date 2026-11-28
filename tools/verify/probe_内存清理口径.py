# -*- coding: utf-8 -*-
"""验证「我们的内存清理」到底动了什么：工作集 -> 待机列表。

做法：起一个子进程吃 600MB 常驻内存，用与 memory_cleaner 相同的 EmptyWorkingSet
去清它的工作集，前后对比「该进程 RSS / 系统可用 / 待机缓存(standby) / 空闲」。

用法：python tools\\verify\\probe_内存清理口径.py
"""

import ctypes
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes

import psutil

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from modules import memory_cleaner  # noqa: E402

PS = (
    shutil.which("powershell.exe")
    or r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
)

CHILD_CODE = """
import time
import psutil
block = bytearray(600 * 1024 * 1024)
for offset in range(0, len(block), 4096):
    block[offset] = 1
print(psutil.Process().pid, flush=True)
time.sleep(120)
"""


def counters():
    """读取 Windows 内存计数（available / standby / free / modified）。"""
    names = {
        "available": "available bytes",
        "standby_core": "standby cache core bytes",
        "standby_normal": "standby cache normal priority bytes",
        "standby_reserve": "standby cache reserve bytes",
        "modified": "modified page list bytes",
        "free_zero": "free & zero page list bytes",
        "cache": "cache bytes",
    }
    script = (
        '$c = Get-Counter -Counter "\\Memory\\*" -ErrorAction Stop; '
        "$c.CounterSamples | ForEach-Object { \"{0}|{1}\" -f $_.Path.ToLower(), [int64]$_.CookedValue }"
    )
    out = subprocess.check_output([PS, "-NoProfile", "-Command", script], text=True)
    raw = {}
    for line in out.strip().splitlines():
        if "|" not in line:
            continue
        path, value = line.rsplit("|", 1)
        raw[path.rsplit("\\", 1)[-1].strip()] = int(value)
    return {key: raw.get(name, 0) for key, name in names.items()}


def standby_total(values):
    return (
        values.get("standby_core", 0)
        + values.get("standby_normal", 0)
        + values.get("standby_reserve", 0)
    )


def empty_one(pid):
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi.EmptyWorkingSet.argtypes = [wintypes.HANDLE]
    psapi.EmptyWorkingSet.restype = wintypes.BOOL
    handle = kernel32.OpenProcess(0x0400 | 0x0100, False, pid)   # QUERY_INFO|SET_QUOTA
    if not handle:
        return False
    try:
        return bool(psapi.EmptyWorkingSet(handle))
    finally:
        kernel32.CloseHandle(handle)


def mb(value):
    return value / 1024.0 / 1024.0


def main():
    info_before = memory_cleaner.get_memory_info()
    counters_before = counters()
    
    proc = subprocess.Popen(
        [sys.executable, "-c", CHILD_CODE], stdout=subprocess.PIPE, text=True
    )
    child_pid = int(proc.stdout.readline().strip())
    time.sleep(1.2)
    child = psutil.Process(child_pid)
    rss_before = child.memory_info().rss
    
    info_busy = memory_cleaner.get_memory_info()
    counters_busy = counters()
    
    ok = empty_one(child_pid)
    time.sleep(0.4)
    rss_after = child.memory_info().rss
    info_after = memory_cleaner.get_memory_info()
    counters_after = counters()
    
    time.sleep(2.5)
    counters_later = counters()
    info_later = memory_cleaner.get_memory_info()
    
    print("系统总内存 %.1f GB" % (mb(info_before["total"]) / 1024))
    print("子进程 600MB 常驻，EmptyWorkingSet 调用结果：%s" % ok)
    print("")
    print("%-20s %11s %11s %11s %11s" % ("指标", "清理前基线", "子进程占用", "清理后0.4s", "清理后3s"))
    rows = [
        ("子进程 RSS", mb(rss_before), mb(rss_before), mb(rss_after), mb(rss_after)),
        ("系统可用 available", mb(info_before["available"]), mb(info_busy["available"]),
         mb(info_after["available"]), mb(info_later["available"])),
        ("待机缓存 standby", mb(standby_total(counters_before)), mb(standby_total(counters_busy)),
         mb(standby_total(counters_after)), mb(standby_total(counters_later))),
        ("空闲 free+zero", mb(counters_before["free_zero"]), mb(counters_busy["free_zero"]),
         mb(counters_after["free_zero"]), mb(counters_later["free_zero"])),
        ("已修改页 modified", mb(counters_before["modified"]), mb(counters_busy["modified"]),
         mb(counters_after["modified"]), mb(counters_later["modified"])),
        ("缓存 cache bytes", mb(counters_before.get("cache", 0)), mb(counters_busy.get("cache", 0)),
         mb(counters_after.get("cache", 0)), mb(counters_later.get("cache", 0))),
    ]
    for label, *values in rows:
        print("%-20s %8.0f MB %8.0f MB %8.0f MB %8.0f MB" % (label, *values))
    
    gap_before = counters_before["available"] - (
        standby_total(counters_before) + counters_before["free_zero"]
    )
    print("")
    print("口径核对：available - (standby + free) = %.0f MB（≈0 说明 available 已经把待机算进去了）"
          % mb(abs(gap_before)))
    
    proc.terminate()
    proc.wait(timeout=5)
    
    print("")
    print("当前内存 TOP 8 进程：")
    for row in memory_cleaner.get_top_processes(8):
        print("  %-28s %8.0f MB  pid=%s" % (row["name"], mb(row["memory"]), row["pid"]))

if __name__ == "__main__":
    main()
