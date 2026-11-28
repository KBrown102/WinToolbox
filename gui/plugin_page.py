# -*- coding: utf-8 -*-
"""插件界面上下文：插件 ui.py 里能用的那一小组能力。

插件界面只认这个对象，不认主窗口、不认组件中心页。这样同一份界面代码
既能塞进组件中心的详情页，也能塞进 `--app <id>` 的独立窗口。

典型写法：

    def build(page):
        ttk.Label(page.container, text="启用").pack(anchor="w")
        page.var("switch", bool(page.section_config().get("enabled")))
"""

import tkinter as tk

from modules import plugins_host
from modules import settings


class PageContext:
    """一个组件的一个界面实例。"""

    def __init__(self, plugin, container, app=None, host=None, standalone=False):
        self.plugin = plugin
        self.container = container
        self.app = app
        self.host = host                      # 组件中心页（独立窗口模式下为 None）
        self.standalone = bool(standalone)    # 独立窗口里没有「返回列表」
        self._vars = {}
        self._refresh_hooks = []

    # ------------------------------------------------------------ 身份
    @property
    def id(self):
        return self.plugin.id

    @property
    def name(self):
        return self.plugin.name

    @property
    def section(self):
        return self.plugin.section

    @property
    def manager_key(self):
        return self.plugin.manager_key or self.plugin.id

    @property
    def suffix(self):
        """控件命名后缀（var_<后缀>_xxx），沿用 manifest 的 managerKey。"""
        return self.plugin.manager_key or self.plugin.id

    # ------------------------------------------------------------ 配置
    def load(self):
        return settings.load_config()

    def section_config(self):
        return self.load().get(self.section) or {}

    def save(self, config):
        return settings.save_config(config)

    def update_section(self, values):
        """写回本组件的配置段；返回是否写盘成功。"""
        config = self.load()
        config.setdefault(self.section, {}).update(values)
        return self.save(config)

    # ------------------------------------------------------------ 后台对象
    def manager(self):
        if self.app is None:
            return None
        components = getattr(self.app, "components", None)
        if isinstance(components, dict) and self.id in components:
            return components[self.id]
        legacy = {"space_watch": "monitor", "shelf": "shelf",
                  "github_accel": "github_accel", "steam_accel": "steam_accel"}
        return getattr(self.app, legacy.get(self.id, ""), None)

    def apply(self):
        """让宿主按最新配置重应用组件。"""
        if self.app is not None and hasattr(self.app, "apply_component_config"):
            self.app.apply_component_config()
        else:
            manager = self.manager()
            if manager is not None:
                try:
                    manager.apply(self.section_config())
                except Exception:  # noqa: BLE001
                    pass

    def set_status(self, text):
        if self.app is not None and hasattr(self.app, "set_status"):
            self.app.set_status(text)

    def notify(self, title, message):
        """托盘通知（独立窗口没有托盘时退化为状态栏）。"""
        tray = getattr(self.app, "tray", None) if self.app is not None else None
        if tray is not None:
            try:
                tray.notify(message, title)
                return
            except Exception:  # noqa: BLE001
                pass
        if self.app is not None and hasattr(self.app, "set_status"):
            self.app.set_status("%s：%s" % (title, message))

    # ------------------------------------------------------------ 控件状态
    def var(self, name, value=None, kind="str"):
        """页面级 tk 变量（按名字缓存，重建页面时重新创建）。"""
        existing = self._vars.get(name)
        if existing is not None:
            return existing
        if kind == "bool":
            created = tk.BooleanVar(master=self.container, value=bool(value))
        elif kind == "int":
            created = tk.IntVar(master=self.container, value=int(value or 0))
        else:
            created = tk.StringVar(master=self.container, value="" if value is None else str(value))
        self._vars[name] = created
        return created

    def get_var(self, name):
        return self._vars.get(name)

    def drop(self):
        """页面销毁时调用：清掉变量与刷新钩子。"""
        self._vars.clear()
        self._refresh_hooks = []

    # ------------------------------------------------------------ 状态刷新
    def set_enabled_switch(self, switch):
        """登记本页的开关控件；组件中心刷新列表时同步它的状态。"""
        self.enabled_switch = switch

    def on_refresh(self, callback):
        """登记一个「刷新状态」回调，宿主在状态变化时统一调用。"""
        self._refresh_hooks.append(callback)

    def refresh_status(self):
        for callback in self._refresh_hooks:
            try:
                callback()
            except tk.TclError:
                pass
            except Exception:  # noqa: BLE001 界面逻辑不应打断整体刷新
                pass

    def refresh_list(self):
        """让组件中心的卡片与状态行重算。"""
        if self.host is not None and hasattr(self.host, "refresh"):
            self.host.refresh()


def build_page(plugin, container, app=None, host=None, standalone=False):
    """按插件声明的界面模块构建页面；返回 PageContext（没有 ui 模块返回 None）。"""
    page = PageContext(plugin, container, app=app, host=host, standalone=standalone)
    module = plugin.ui_module()
    if module is None:
        return None
    module.build(page)
    return page


def load_ui_by_id(plugin_id, container, app=None, host=None, standalone=False):
    plugin = plugins_host.get(plugin_id)
    if plugin is None:
        return None
    return build_page(plugin, container, app=app, host=host, standalone=standalone)
