# -*- coding: utf-8 -*-
"""清理之后，那 600MB 到底什么时候变成「可用内存」。

EmptyWorkingSet 把私有脏页摘出来 -> 进「已修改页」列表 -> 懒写盘后变空闲。
这个脚本按时间点采样，看 available / free / modified / standby 怎么走。

用法：python tools\\verify\\probe_内存清理后续.py
"""

import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from probe_内存清理口径 import counters, standby_total, empty_one, mb, CHILD_CODE  # noqa: E402
from modules import memory_cleaner  # noqa: E402


def snapshot(label):
    values = counters()
    info = memory_cleaner.get_memory_info()
    print("%-12s available %7.0f MB | free %6.0f MB | standby %7.0f MB | modified %6.0f MB"
          % (label, mb(info["available"]), mb(values["free_zero"]),
             mb(standby_total(values)), mb(values["modified"])))
    return info, values


print("-- 基线 --")
snapshot("基线")

proc = subprocess.Popen([sys.executable, "-c", CHILD_CODE], stdout=subprocess.PIPE, text=True)
child_pid = int(proc.stdout.readline().strip())
time.sleep(1.5)
snapshot("子进程占满")

ok = empty_one(child_pid)
print("EmptyWorkingSet -> %s" % ok)

for mark in (1, 5, 10, 20):
    time.sleep(mark - (0 if mark == 1 else prev))
    snapshot("+%ds" % mark)
    prev = mark

proc.terminate()
proc.wait(timeout=5)
print("-- 子进程已退出 --")
snapshot("结束后")
