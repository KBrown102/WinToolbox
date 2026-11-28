# -*- coding: utf-8 -*-
"""应用卸载页的行对象池与两段刷新验证（全部假数据，不读真注册表）。

检查：
 1. 建页不自动读注册表；on_show 才读
 2. 行 iid 稳定（注册表键），刷新后选中行不丢
 3. 数据不变再刷：行对象复用，不重建
 4. 图标第二段到货：行 iid 不变，只有图标变
 5. 搜索合并执行，离场的行进池，清空搜索搬回同一批行
 6. 大小/版本等字段变化写进同一行
 7. 10 秒内切回不重复读注册表
 8. 选中行的映射跟着走（换行不影响 _selected_app）
"""

import os
import sys
import time
import tkinter as tk
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import tab_uninstall, theme   # noqa: E402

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


def make_apps():
    specs = [
        ("7-Zip", "23.01", "Igor Pavlov", r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\7-Zip"),
        ("Chrome", "120.0", "Google LLC", r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Google Chrome"),
        ("WeChat", "3.9.9", "Tencent", r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\WeChat"),
        ("Steam", "2.10", "Valve", r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Steam"),
        ("Notepad++", "8.6", "Notepad++ Team", r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Notepad++"),
    ]
    apps = []
    for name, version, publisher, key in specs:
        apps.append({
            "name": name,
            "version": version,
            "publisher": publisher,
            "key_path": key,
            "install_date": "20260101",
            "size_kb": 1024 * 100,
            "uninstall_string": r'"C:\Program Files\%s\uninst.exe"' % name,
            "install_location": r"C:\Program Files\%s" % name,
            "display_icon": "",
            "_icon": None,
        })
    return apps


APPS = make_apps()
calls = {"count": 0}


def fake_list():
    calls["count"] += 1
    return [dict(app) for app in APPS]


def fake_icon(app, size=16):
    seed = sum(ord(ch) for ch in (app.get("name") or ""))
    return Image.new("RGBA", (16, 16), (seed % 255, (seed * 5) % 255, 30, 255))


tab_uninstall.app_uninstaller.list_installed_apps = fake_list
tab_uninstall.icon_extract.get_icon_for_app = fake_icon

root = tk.Tk()
root.geometry("1180x760")
theme.init(root)
app = DummyApp()
tab = tab_uninstall.UninstallTab(root, app=app)
tab.pack(fill="both", expand=True)
root.update()

check("建页后没有立刻读注册表", calls["count"] == 0, "实际 %d 次" % calls["count"])
check("建页后表格为空", len(tab.tree.get_children()) == 0)


def pump(seconds=1.0, until=None):
    deadline = time.time() + seconds
    while time.time() < deadline:
        root.update()
        time.sleep(0.02)
        if until is not None and until():
            break


tab.on_show()
pump(3, until=lambda: len(tab.tree.get_children()) >= len(APPS))
check("on_show 才读注册表", calls["count"] == 1)
check("行数与程序数一致", len(tab.tree.get_children()) == len(APPS),
      "表格 %d / 数据 %d" % (len(tab.tree.get_children()), len(APPS)))
check("iid 用注册表键", tab.tree.get_children()[0] == APPS[0]["key_path"],
      str(tab.tree.get_children()[:1]))

# 等图标阶段把图标补上
pump(3, until=lambda: all(a.get("_icon") is not None for a in tab.all_apps))
root.update()
images_after_icons = {iid: tab.tree.item(iid, "image") for iid in tab.tree.get_children()}
check("图标阶段没有重建行", list(tab.tree.get_children()) == [a["key_path"] for a in APPS])
check("图标已写进行", any(images_after_icons.values()), str(images_after_icons))

# 选中一行，再刷新：选中不该丢
tab.tree.selection_set(APPS[2]["key_path"])
check("选中映射正确", tab._selected_app()["name"] == "WeChat", str(tab._selected_app()))
tab.refresh()
pump(3, until=lambda: tab.all_apps and len(tab.tree.get_children()) == len(APPS))
root.update()
check("刷新后选中行还在", tab.tree.selection() and tab.tree.selection()[0] == APPS[2]["key_path"],
      str(tab.tree.selection()))
check("刷新后选中映射仍正确", tab._selected_app()["name"] == "WeChat")
check("刷新后 iid 集合不变",
      list(tab.tree.get_children()) == [a["key_path"] for a in APPS])

# 改一条数据再刷同一个列表：只改值
tab.all_apps[0]["size_kb"] = 1024 * 2048
tab.apply_filter()
root.update()
values = tab.tree.item(APPS[0]["key_path"], "values")
check("大小变化写进同一行", values[4] == "2048.0 MB", str(values[4]))

# 搜索
tab.var_filter.set("tencent")
pump(0.8)
check("搜索按发布者命中", len(tab.tree.get_children()) == 1,
      str(tab.tree.get_children()))
check("离场行进了对象池", len(tab.row_pool.pool) == len(APPS) - 1,
      "池内 %d" % len(tab.row_pool.pool))
tab.var_filter.set("")
pump(0.8)
check("清空搜索后行全部回来", len(tab.tree.get_children()) == len(APPS))
check("搬回后池已清空", len(tab.row_pool.pool) == 0)

# 过滤条件合并：一口气改三次不该触发三次重排
rebuilt = [0]
original_sync = tab.row_pool.sync


def counting_sync(rows):
    rebuilt[0] += 1
    return original_sync(rows)


tab.row_pool.sync = counting_sync
tab.var_filter.set("c")
tab.var_filter.set("ch")
tab.var_filter.set("chr")
pump(0.7)
tab.row_pool.sync = original_sync
check("连续输入只重排一次", rebuilt[0] == 1, "实际 %d 次" % rebuilt[0])

# 切页有效期
count_before = calls["count"]
tab.on_show()
root.update()
check("10 秒内切回不重复读注册表", calls["count"] == count_before,
      "%d -> %d" % (count_before, calls["count"]))

print("\n%d 项通过，%d 项未通过" % (passed, failed))
root.destroy()
sys.exit(1 if failed else 0)
