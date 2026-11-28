# -*- coding: utf-8 -*-
"""内存页的行为验证（全部用假数据，不真清内存、不动待机列表）。

检查：
 1. 建页即刷新，待机与空闲两栏有值
 2. 计数器读不到时两栏给出失败提示而不是崩
 3. 一键清理日志区分「工作集摘除」和「可用内存变化」
 4. 清空待机列表会打出前后待机/空闲对比
 5. 清理结束后按钮恢复可用
"""

import os
import sys
import time
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import theme  # noqa: E402

GB = 1024 ** 3
MB = 1024 ** 2

passed = 0
failed = 0


def check(name, condition, extra=""):
    global passed, failed
    if condition:
        passed += 1
        print("[OK] %s" % name)
    else:
        failed += 1
        print("[FAIL] %s %s" % (name, extra))


class DummyApp(object):
    def __init__(self):
        self.status = ""

    def set_status(self, text):
        self.status = text


root = tk.Tk()
root.geometry("1180x760")
theme.init(root)
app = DummyApp()

import gui.tab_memory as tm  # noqa: E402
from modules import memory_cleaner as mc  # noqa: E402

tm.messagebox.askyesno = lambda *args, **kwargs: True

STATE = {"standby": 5 * GB, "free": GB / 2, "ok": True, "purged": False}
INFO = {
    "total": 32 * GB,
    "available": 20 * GB,
    "used": 12 * GB,
    "percent": 37.0,
    "page_total": 40 * GB,
    "page_available": 25 * GB,
}

mc.get_memory_info = lambda: dict(INFO)
mc.get_top_processes = lambda limit=8: [
    {"pid": 100, "name": "demo.exe", "memory": 800 * MB},
    {"pid": 200, "name": "other.exe", "memory": 400 * MB},
]
tm.icon_extract.exe_from_pid = lambda pid: ""
tm.icon_extract.extract_exe_icon = lambda path, size=16: None


def fake_details():
    if not STATE["ok"]:
        return {"ok": False, "available": 0, "standby": 0, "free_zero": 0,
                "standby_core": 0, "standby_normal": 0, "standby_reserve": 0,
                "modified": 0, "cache": 0}
    return {
        "ok": True,
        "available": STATE["standby"] + STATE["free"],
        "standby": STATE["standby"],
        "standby_core": 0,
        "standby_normal": STATE["standby"],
        "standby_reserve": 0,
        "free_zero": STATE["free"],
        "modified": 100 * MB,
        "cache": 200 * MB,
    }


mc.get_memory_details = fake_details
mc.empty_working_sets = lambda exclude_pids=None, progress_cb=None: {
    "success": 120, "failed": 4, "trimmed": 900 * MB, "freed": 3 * MB
}
mc.flush_system_cache = lambda: True


def fake_purge():
    STATE["standby"] = 40 * MB
    STATE["free"] = 5 * GB
    return {"ok": True, "status": 0, "error": ""}


mc.purge_standby = fake_purge

tab = tm.MemoryTab(root, app=app)
tab.pack(fill="both", expand=True)


def pump(seconds=3.0, until=None):
    deadline = time.time() + seconds
    while time.time() < deadline:
        root.update()
        if until and until():
            return True
        time.sleep(0.02)
    return bool(until and until())


pump(2.0, lambda: tab.var_standby.get() != "-")
check("建页即刷新，待机能耗费有值", tab.var_standby.get() == "5.0 GB", tab.var_standby.get())
check("空闲内存有值", tab.var_free.get() == "512.0 MB", tab.var_free.get())
check("使用率进度条与数据一致", int(tab.bar["value"]) == 37, str(tab.bar["value"]))

# 计数器不可用
STATE["ok"] = False
tab.refresh()
pump(2.0, lambda: "读取失败" in tab.var_standby.get())
check("计数器失败时给出提示", "读取失败" in tab.var_standby.get(), tab.var_standby.get())
STATE["ok"] = True
tab.refresh()
pump(2.0, lambda: tab.var_standby.get() == "5.0 GB")

tab.clean_memory()
pump(3.0, lambda: "可用内存变化" in tab.log_box.get("1.0", "end"))
log = tab.log_box.get("1.0", "end")
check("日志写明工作集摘除", "工作集摘除：900.0 MB" in log, log.strip().replace("\n", " | ")[:160])
check("日志写明可用内存变化", "可用内存变化：3.0 MB" in log, log.strip().replace("\n", " | ")[:160])
check("清理后按钮恢复可用", str(tab.btn_clean["state"]) == "normal", str(tab.btn_clean["state"]))

tab.purge_standby()
pump(3.0, lambda: "待机减少" in tab.log_box.get("1.0", "end"))
log = tab.log_box.get("1.0", "end")
check("日志记录清理前待机", "清理前：待机 5.0 GB" in log, log.strip().replace("\n", " | ")[:200])
check("日志记录清理后待机", "清理后：待机 40.0 MB" in log, log.strip().replace("\n", " | ")[:200])
check("日志算出待机与空闲变化", "待机减少 5.0 GB" in log and "空闲增加" in log,
      log.strip().replace("\n", " | ")[:200])
check("成功文案进了状态栏", "待机列表已清空" in app.status, app.status)
pump(3.0, lambda: tab.var_standby.get() == "40.0 MB")
check("待机两栏已刷新", tab.var_standby.get() == "40.0 MB", tab.var_standby.get())

print("")
print("结果：通过 %d / 失败 %d" % (passed, failed))
root.destroy()
sys.exit(1 if failed else 0)
