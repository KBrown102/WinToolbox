# -*- coding: utf-8 -*-
"""插件容错冒烟：manifest 缺失 / 坏 JSON / 缺字段 三种情况，卡片列表和错误行怎么表现。

脚本会临时挪走、改坏 plugins 下的 manifest，结束时在 finally 里还原。
用法：python tools\\verify\\smoke_插件容错.py
"""
import io
import json
import os
import shutil
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import tab_widgets          # noqa: E402
from modules import plugins_host    # noqa: E402

failures = []


def check(name, ok, detail=""):
    print("[%s] %s %s" % ("PASS" if ok else "FAIL", name, detail))
    if not ok:
        failures.append(name)


class DummyApp(object):
    components = {}

    def set_status(self, text):
        pass


def build_tab():
    root = tk.Tk()
    root.geometry("900x700")
    tab = tab_widgets.WidgetsTab(root, app=DummyApp())
    root.update()
    return root, tab


SHELF = os.path.join(ROOT, "plugins", "shelf", "manifest.json")
SHELF_BAK = SHELF + ".bak"
DEMO_DIR = os.path.join(ROOT, "plugins", "zz_demo_bad")

try:
    # ---------- 1. manifest 缺失 ----------
    shutil.move(SHELF, SHELF_BAK)
    plugins_host.load_plugins(force=True)
    ids = [p.id for p in plugins_host.plugins()]
    errs = plugins_host.errors()
    check("缺 manifest 的目录不进列表", "shelf" not in ids, str(ids))
    check("缺 manifest 记一条错误", any(e[0] == "shelf" for e in errs), str(errs))
    root, tab = build_tab()
    check("列表少一张卡", "shelf" not in tab._cards, str(sorted(tab._cards.keys())))
    check("列表多一行错误提示", any(
        isinstance(w, tk.Label) and "加载失败" in str(w.cget("text"))
        for w in tab._list_frame.winfo_children()
        if isinstance(w, tk.Label)), "见 _list_frame")
    root.destroy()

    # ---------- 2. 坏 JSON ----------
    shutil.move(SHELF_BAK, SHELF)
    with io.open(SHELF, encoding="utf-8") as fh:
        good = fh.read()
    io.open(SHELF, "w", encoding="utf-8").write(good[: len(good) // 2])
    plugins_host.load_plugins(force=True)
    check("坏 JSON 不进列表", "shelf" not in [p.id for p in plugins_host.plugins()])
    check("坏 JSON 有错误信息", any(e[0] == "shelf" for e in plugins_host.errors()),
          str(plugins_host.errors()))
    io.open(SHELF, "w", encoding="utf-8").write(good)

    # ---------- 3. 缺必需字段 ----------
    data = json.loads(good)
    data.pop("name", None)
    io.open(SHELF, "w", encoding="utf-8").write(json.dumps(data, ensure_ascii=False, indent=2))
    plugins_host.load_plugins(force=True)
    check("缺 name 被拒", "shelf" not in [p.id for p in plugins_host.plugins()], 
          str(plugins_host.errors()))
    io.open(SHELF, "w", encoding="utf-8").write(good)

    # ---------- 4. 完全无关的目录 ----------
    os.makedirs(DEMO_DIR, exist_ok=True)
    io.open(os.path.join(DEMO_DIR, "readme.txt"), "w", encoding="utf-8").write("随便放的东西")
    plugins_host.load_plugins(force=True)
    check("没有 manifest 的目录被忽略而不报错", not plugins_host.errors(),
          str(plugins_host.errors()))

finally:
    if os.path.exists(SHELF_BAK):
        shutil.move(SHELF_BAK, SHELF)
    if os.path.isdir(DEMO_DIR):
        shutil.rmtree(DEMO_DIR)
    plugins_host.load_plugins(force=True)

# ---------- 还原后应回到四个 ----------
ids = [p.id for p in plugins_host.plugins()]
check("还原后回到 4 个组件", len(ids) == 4 and not plugins_host.errors(),
      "%s / %s" % (ids, plugins_host.errors()))

print("=" * 60)
print("结果：%d 项未通过" % len(failures))
sys.exit(0 if not failures else 1)
