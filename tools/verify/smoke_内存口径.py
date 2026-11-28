# -*- coding: utf-8 -*-
"""内存口径与清理接口的静态自检（不真正清空待机列表，不动其它进程）。

用法：python tools\\verify\\smoke_内存口径.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import psutil  # noqa: E402

from modules import memory_cleaner as m  # noqa: E402

PASS = 0
FAIL = 0


def check(name, ok, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("  [PASS] %s %s" % (name, detail))
    else:
        FAIL += 1
        print("  [FAIL] %s %s" % (name, detail))


print("1. 内存明细读取")
details = m.get_memory_details()
check("get_memory_details 可用", details.get("ok") is True, str(details)[:110])
for key in ("standby", "free_zero", "modified", "cache", "available"):
    check("字段 %s 为非负整数" % key, isinstance(details.get(key), int) and details[key] >= 0,
          "%s = %.0f MB" % (key, details.get(key, -1) / 1048576))

print("2. 口径核对：可用 == 待机 + 空闲")
info = m.get_memory_info()
gap = abs(details["available"] - (details["standby"] + details["free_zero"]))
check("计数器 available 与 待机+空闲 一致(±2MB)", gap <= 2 * 1048576, "差 %.1f MB" % (gap / 1048576))
gap2 = abs(info["available"] - details["available"])
check("GlobalMemoryStatusEx 与计数器 available 一致(±2MB)", gap2 <= 2 * 1048576,
      "差 %.1f MB" % (gap2 / 1048576))

print("3. 清理接口形状")
all_pids = psutil.pids()
result = m.empty_working_sets(exclude_pids=all_pids)
check("empty_working_sets 返回 trimmed 字段", "trimmed" in result, str(result))
check("全部排除时 trimmed 为 0", result["trimmed"] == 0, "%d" % result["trimmed"])
check("全部排除时可用内存增量可忽略(<100MB)", result["freed"] < 100 * 1024 * 1024,
      "%.1f MB（系统本身在波动）" % (result["freed"] / 1048576))
check("purge_standby 是普通函数", callable(m.purge_standby), "")

print("")
print("结果：通过 %d / 失败 %d" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
