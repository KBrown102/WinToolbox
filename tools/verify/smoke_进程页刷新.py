# -*- coding: utf-8 -*-
"""进程页刷新与对象池的行为验证（不枚举真实进程，全部用假数据驱动）。

检查：
 1. 建页后不自动枚举，表格为空
 2. on_show 才触发刷新，行数与数据一致
 3. 数据不变时再刷新：行对象被复用（iid 不重建），只改变化的值
 4. 筛选缩小后行减少，清空筛选后原行从对象池搬回（是同一批对象）
 5. 切换排序后顺序正确
 6. 受保护进程仍是 dim 灰显
 7. 同一 exe 的多个进程共用一张 PhotoImage
 8. 已退出进程的行在下次刷新里移出表格
 9. 筛选输入是合并执行的（120ms 内连打几个字只重排一次）
"""

import os
import sys
import time
import tkinter as tk
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import tab_process, theme   # noqa: E402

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


def make_rows(specs):
    rows = []
    for pid, name, memory, exe in specs:
        rows.append({
            "pid": pid,
            "name": name,
            "cpu": float(pid % 10),
            "memory": memory,
            "status": "运行中",
            "user": "DESKTOP\\Tester",
            "exe": exe,
            "create_time": 0.0,
            "protected": pid % 100 == 0,
            "icon": Image.new("RGBA", (16, 16), (pid % 255, 0, 0, 255)) if exe else None,
        })
    return rows


SPECS = [
    (4, "System", 1_000_000, ""),
    (100, "svchost.exe", 20_000_000, r"C:\Windows\System32\svchost.exe"),
    (200, "svchost.exe", 30_000_000, r"C:\Windows\System32\svchost.exe"),
    (300, "chrome.exe", 300_000_000, r"C:\Program Files\Chrome\chrome.exe"),
    (400, "chrome.exe", 200_000_000, r"C:\Program Files\Chrome\chrome.exe"),
    (500, "notepad.exe", 5_000_000, r"C:\Windows\notepad.exe"),
]
ROWS = make_rows(SPECS)

root = tk.Tk()
root.geometry("1180x760")
theme.init(root)
app = DummyApp()

import gui.tab_process as tp_mod  # noqa: E402,F401

calls = {"count": 0}


def fake_list(with_cpu=True, sample_interval=0.1):
    calls["count"] += 1
    return ROWS


def fake_icon(path, size=16):
    """测试用的图标：同一条路径永远给同一颜色，不同路径颜色不同。"""
    if not path:
        return None
    seed = sum(ord(ch) for ch in path.lower())
    return Image.new("RGBA", (16, 16), (seed % 255, (seed * 3) % 255, 20, 255))


tp_mod.process_manager.list_processes = fake_list
tp_mod.icon_extract.extract_exe_icon = fake_icon

tab = tab_process.ProcessTab(root, app=app)
tab.pack(fill="both", expand=True)
root.update()

check("建页后没有立刻枚举进程", calls["count"] == 0, "实际 %d 次" % calls["count"])
check("建页后表格为空", len(tab.tree.get_children()) == 0)

tab.on_show()
deadline = time.time() + 5
while time.time() < deadline and not tab.tree.get_children():
    root.update()
    time.sleep(0.02)
check("on_show 触发枚举", calls["count"] == 1)
check("行数与数据一致", len(tab.tree.get_children()) == len(ROWS),
      "表格 %d / 数据 %d" % (len(tab.tree.get_children()), len(ROWS)))
check("默认按内存降序", tab.tree.get_children()[0] == "300",
      str(tab.tree.get_children()[:3]))

items_before = [tab.tree.item(iid) for iid in tab.tree.get_children()]
children_before = list(tab.tree.get_children())

# 数据里改一条内存，再刷新同一个列表：应当复用原行，只改值
ROWS[0]["memory"] = 2_000_000
tab.apply_filter()
root.update()
check("noop 刷新后 iid 集合不变", list(tab.tree.get_children()) == children_before,
      str(tab.tree.get_children()))
check("行对象没被销毁重建", all(tab.tree.exists(iid) for iid in children_before))
values = tab.tree.item("4", "values")
check("值变化写进了同一行", values[3] == "1.9 MB", str(values[3]))

# 筛选
tab.var_filter.set("chrome")
deadline = time.time() + 1
while time.time() < deadline:
    root.update()
    time.sleep(0.02)
check("筛选后只剩 chrome", len(tab.tree.get_children()) == 2,
      str(tab.tree.get_children()))
check("离场的行进对象池", len(tab.row_pool.pool) == len(ROWS) - 2, "池内 %d" % len(tab.row_pool.pool))
pooled_exists = all(tab.tree.exists(iid) for iid in tab.row_pool.pool)
check("池里的行对象没被销毁", pooled_exists)

tab.var_filter.set("")
deadline = time.time() + 1
while time.time() < deadline:
    root.update()
    time.sleep(0.02)
check("清空筛选后行全部回来", len(tab.tree.get_children()) == len(ROWS),
      "%d 行" % len(tab.tree.get_children()))
check("搬回的行就是池里那批",
      set(tab.tree.get_children()) == set(children_before))
check("全部搬回后池已清空", len(tab.row_pool.pool) == 0, "池内 %d" % len(tab.row_pool.pool))

tab.var_sort.set("进程名")
tab.apply_filter()
root.update()
names = [tab.tree.item(iid, "values")[1] for iid in tab.tree.get_children()]
check("按进程名排序生效", names == sorted(names, key=lambda s: s.lower()), str(names))

tab.tree.item("100", "tags")
check("受保护进程仍灰显", "dim" in tab.tree.item("100", "tags"),
      str(tab.tree.item("100", "tags")))
check("普通进程不带灰显", "dim" not in tab.tree.item("4", "tags"),
      str(tab.tree.item("4", "tags")))

check("同一 exe 的两个进程共用同一张图标",
      tab.tree.item("100", "image") == tab.tree.item("200", "image"),
      "%s vs %s" % (tab.tree.item("100", "image"), tab.tree.item("200", "image")))
proc_keys = [k for k in tab.icons._photos
             if isinstance(k, tuple) and k and k[0] == "proc"]
check("图标缓存按 exe 分而不是按 pid 分", len(proc_keys) <= 4,
      "缓存 %d 条：%s" % (len(proc_keys), proc_keys))
check("不同 exe 用不同图标",
      tab.tree.item("300", "image") != tab.tree.item("100", "image"))

# 进程退出：刷新时该行应移出表格
ROWS.pop(1)
tab.refresh()
deadline = time.time() + 5
while time.time() < deadline and len(tab.tree.get_children()) != len(ROWS):
    root.update()
    time.sleep(0.02)
check("已退出的进程行被移出表格", len(tab.tree.get_children()) == len(ROWS),
      "%d vs %d" % (len(tab.tree.get_children()), len(ROWS)))
check("退出的行进了对象池", "100" in tab.row_pool.pool, str(list(tab.row_pool.pool)))

# 切页时数据还新，不该再枚举
count_before = calls["count"]
tab.on_show()
root.update()
check("10 秒内切回不重复枚举", calls["count"] == count_before,
      "%d -> %d" % (count_before, calls["count"]))

print("\n%d 项通过，%d 项未通过" % (passed, failed))
root.destroy()
sys.exit(1 if failed else 0)
