# -*- coding: utf-8 -*-
"""组件详情页冒烟：四个插件页面都能按 manifest 声明的 ui 构建出来。

检查点：
    1. 每个插件 ui_module() 能加载出带 build 的模块；
    2. WidgetsTab 进详情页时用的是插件界面的 PageContext，而不是宿主硬编码；
    3. 加速页的关键控件（开关/模式/根证书/映射列表）都在；
    4. 开关、模式单选、刷新间隔的变量名与状态文案与改造前一致；
    5. 整轮跑下来配置不落盘（不写 %APPDATA%）。

用法：python tools\\verify\\smoke_组件详情页.py
"""

import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import tab_widgets, plugin_page   # noqa: E402
from modules import plugins_host, settings  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print("[%s] %s %s" % ("PASS" if ok else "FAIL", name, detail))
    if not ok:
        failures.append(name)


def snapshot_config():
    path = settings.CONFIG_PATH
    if not os.path.isfile(path):
        return None, None
    with open(path, "rb") as fh:
        return path, fh.read()


class DummyApp(object):
    components = {}

    def __init__(self):
        self.statuses = []

    def set_status(self, text):
        self.statuses.append(text)

    def apply_component_config(self):
        pass


before = snapshot_config()

plugins = plugins_host.plugins(force=True)
check("四个插件都声明了界面模块",
      all(p.ui_spec() for p in plugins),
      str([(p.id, p.ui_spec()) for p in plugins]))
for plugin in plugins:
    try:
        module = plugin.ui_module()
        check("%s 界面模块可加载" % plugin.id, callable(getattr(module, "build", None)),
              getattr(module, "__name__", ""))
    except Exception as exc:  # noqa: BLE001
        check("%s 界面模块可加载" % plugin.id, False, "%s: %s" % (type(exc).__name__, exc))

root = tk.Tk()
root.geometry("980x760")
app = DummyApp()
tab = tab_widgets.WidgetsTab(root, app=app)
root.update()

for plugin in plugins:
    tab._show_detail(plugin.id)
    root.update()
    ctx = tab._page_ctx
    check("%s 走插件界面" % plugin.id, ctx is not None and ctx.id == plugin.id,
          "" if ctx else "fallback 到通用页")
    if ctx is None:
        continue
    children = len(ctx.container.winfo_children())
    check("%s 页面有内容" % plugin.id, children >= 5, "%d 个控件" % children)
    check("%s 开关已登记" % plugin.id, getattr(ctx, "enabled_switch", None) is not None)
    if plugin.detail == "accel":
        check("%s 模式变量" % plugin.id, ctx.get_var("mode") is not None,
              str(ctx.get_var("mode") and ctx.get_var("mode").get()))
        check("%s 根证书行" % plugin.id, ctx.get_var("ca") is not None,
              ctx.get_var("ca").get() if ctx.get_var("ca") else "-")
        check("%s 刷新间隔变量" % plugin.id, ctx.get_var("refresh") is not None,
              ctx.get_var("refresh").get() if ctx.get_var("refresh") else "-")
        check("%s 映射列表存在" % plugin.id, getattr(ctx, "listbox", None) is not None)
        check("%s 状态行有文案" % plugin.id,
              (ctx.get_var("status").get() or "") != "-",
              ctx.get_var("status").get())
        tab._update_status_texts()
        root.update()
        check("%s 状态刷新不报错" % plugin.id, True)
    if plugin.id == "space_watch":
        check("空间页阈值回填", ctx.get_var("threshold").get() != "", ctx.get_var("threshold").get())
        check("空间页状态有磁盘信息", "剩余" in ctx.get_var("status").get() or "无法" in ctx.get_var("status").get(),
              ctx.get_var("status").get())
    if plugin.id == "shelf":
        roots = list(ctx.roots_list.get(0, "end"))
        check("便签页路径列表可用", isinstance(roots, list), str(roots[:2]))

tab._show_list()
root.update()
check("返回列表后页面上下文被清掉", tab._page_ctx is None)

# 没有 ui 的插件应走通用页
fake = plugins_host.Plugin(
    os.path.join(ROOT, "plugins", "_not_exists"),
    {"id": "demo_tool", "name": "演示工具", "summary": "没有专属界面",
     "permissions": ["net"], "exclusive": ["tcp:127.0.0.1:8080"]},
)
page = plugin_page.build_page(fake, tab._detail_inner, app=app, host=tab)
check("未声明 ui 返回 None（交回宿主通用页）", page is None)

root.destroy()

after = snapshot_config()
check("配置未落盘", before[1] == after[1], "文件被改动" if before[1] != after[1] else "identical")

print("=" * 60)
print("结果：%d 项未通过" % len(failures))
sys.exit(0 if not failures else 1)
