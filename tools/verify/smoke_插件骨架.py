# -*- coding: utf-8 -*-
"""插件骨架冒烟：manifest 发现、契约字段、卡片由插件生成、三种详情页都能渲染。

用法：python tools\\verify\\smoke_插件骨架.py
"""
import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import tab_widgets          # noqa: E402
from modules import plugins_host, settings  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print("[%s] %s %s" % ("PASS" if ok else "FAIL", name, detail))
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- 契约层
plugins = plugins_host.plugins(force=True)
check("发现 5 个组件", len(plugins) == 5, str([p.id for p in plugins]))
check("manifest 无错误", not plugins_host.errors(), str(plugins_host.errors()))
ordered = [p.order for p in plugins]
check("按 order 升序", ordered == sorted(ordered), str(ordered))
for plugin in plugins:
    check("%s 有 section" % plugin.id, bool(plugin.section), plugin.section)
    check("%s 声明了详情页类型" % plugin.id, plugin.detail in
          ("space", "shelf", "accel", "generic"), plugin.detail)
    check("%s 有 component.py" % plugin.id,
          os.path.isfile(plugin.component_path()))
    check("%s 的可执行工厂可加载" % plugin.id,
          callable(plugin.factory()) if plugin.has_manager else True)

accel = plugins_host.get("github_accel")
check("443 独占声明存在", "tcp:127.0.0.1:443" in accel.exclusive, str(accel.exclusive))
check("isolate 标记", accel.isolate is True)
config = settings.load_config()
check("每个组件的配置段都在", all(p.section in config for p in plugins),
      str(sorted(config.keys())))


# ---------------------------------------------------------------- UI 层
class DummyApp(object):
    components = {}

    def set_status(self, text):
        print("  status:", text)


root = tk.Tk()
root.geometry("900x700")
tab = tab_widgets.WidgetsTab(root, app=DummyApp())
root.update()

cards = getattr(tab, "_cards", {})
check("卡片按插件生成", set(cards.keys()) == set(p.id for p in plugins),
      str(sorted(cards.keys())))
for plugin_id, card in cards.items():
    check("%s 卡片带开关" % plugin_id, card["switch"] is not None)
    check("%s 卡片带状态行" % plugin_id, isinstance(card["status"], tk.StringVar))

# 逐个进详情页：真实渲染一遍，出错会抛异常
for plugin in plugins:
    tab._show_detail(plugin.id)
    root.update()
    check("%s 详情页可渲染" % plugin.id, tab._detail_key == plugin.id,
          tab._detail_key)

# 未声明专属界面的组件走通用页
fake = plugins_host.Plugin(
    os.path.join(ROOT, "plugins", "_not_exists"),
    {"id": "demo_tool", "name": "演示工具", "summary": "没有专属界面",
     "permissions": ["net"], "exclusive": ["tcp:127.0.0.1:8080"]},
)
tab._build_detail = None
tab._detail_key = "demo_tool"
tab._build_generic_detail(fake)
root.update()
check("通用详情页可渲染", True)

tab._show_list()
root.update()
check("返回列表后详情清空", tab._detail_key is None, str(tab._detail_key))
root.destroy()

print("=" * 60)
print("结果：%d 项未通过" % len(failures))
sys.exit(0 if not failures else 1)
