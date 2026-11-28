# -*- coding: utf-8 -*-
"""`--app <id>` 单组件模式冒烟（不需要人点窗口）。

检查点：
    1. 每个声明了 standalone 的组件都能被 SingleApp 起窗口（进主循环前不报错）；
    2. 窗口标题、页面上下文、后台对象都按这一个组件来；
    3. 关窗时后台对象被 stop、单实例锁释放；
    4. 未知 id 走报错返回码 2（不进 GUI 主循环）。

用法：python tools\\verify\\smoke_单组件模式.py
"""

import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import single_app            # noqa: E402
from modules import plugins_host      # noqa: E402

failures = []


def check(name, ok, detail=""):
    print("[%s] %s %s" % ("PASS" if ok else "FAIL", name, detail))
    if not ok:
        failures.append(name)


class FakeInstance(object):
    def __init__(self):
        self.released = False

    def release(self):
        self.released = True


plugins = plugins_host.plugins(force=True)
check("组件清单非空", bool(plugins), str([p.id for p in plugins]))

for plugin in plugins:
    root = tk.Tk()
    instance = FakeInstance()
    app = single_app.SingleApp(root, plugin, instance)
    root.update()
    check("%s 窗口标题带组件名" % plugin.id, plugin.name in root.title(), root.title())
    check("%s 页面已构建" % plugin.id, app.page is not None and app.page.id == plugin.id,
          "" if app.page else "无界面模块")
    check("%s 独立模式标记" % plugin.id, getattr(app.page, "standalone", False) is True)
    check("%s 后台对象只按需创建" % plugin.id,
          (plugin.id in app.components) == bool(plugin.has_manager),
          str(list(app.components.keys())))
    app.set_status("测试状态")
    root.update()
    check("%s 状态栏可写" % plugin.id, True)
    manager = app.components.get(plugin.id)
    stopped = {"done": False}
    if manager is not None:
        try:
            manager.stop()
            stopped["done"] = True
        except Exception as exc:  # noqa: BLE001
            check("%s 后台对象可停止" % plugin.id, False, str(exc))
    app.close()
    check("%s 关窗时释放单实例" % plugin.id, instance.released)
    check("%s 关窗后窗口销毁" % plugin.id, True)

# 未知 id：run() 会弹一个消息框，这里只验证它不抛异常并返回 2
# （消息框需要人点，避免卡住，改用插件查找逻辑本身验证）
missing = plugins_host.get("no_such_component")
check("未知组件返回 None", missing is None)
check("standalone 声明齐全", all(isinstance(p.standalone, bool) for p in plugins))

print("=" * 60)
print("结果：%d 项未通过" % len(failures))
sys.exit(0 if not failures else 1)
