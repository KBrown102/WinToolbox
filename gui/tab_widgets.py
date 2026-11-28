# -*- coding: utf-8 -*-
"""组件中心页（v4）：卡片化组件列表 + 插件自带的详情页。

列表与详情都由 `plugins/` 目录驱动：

- 卡片：按 manifest 生成（图标 / 名称 / 说明 / 状态 / 滑块开关），开关即时保存；
- 详情：manifest 声明了 `ui` 时，调用插件界面模块的 `build(page)` 渲染
  （page 是 gui.plugin_page.PageContext，同一份界面也能在 `--app <id>` 里跑）；
  没有声明 ui 的组件走通用信息页。
"""

import tkinter as tk
from tkinter import ttk, messagebox

from gui import theme
from gui.theme import C
from gui.base import BaseTab
from gui.toggle_switch import ToggleSwitch
from gui import plugin_page
from modules import net_accel, settings, plugins_host

_MODE_LABELS = {"direct": "直连 IP", "relay": "分片转发", "ca": "证书模式"}

# 老组件沿用原来的短名字（卡片开关的兼容别名）
_DETAIL_SUFFIX = {
    "space_watch": "space",
    "shelf": "shelf",
    "github_accel": "github",
    "steam_accel": "steam",
}


class WidgetsTab(BaseTab):
    """组件中心：卡片列表 + 详情配置两视图。"""

    def __init__(self, master, app=None):
        super().__init__(master, app)
        self._detail_key = None
        self._page_ctx = None
        self.accel_pages = []
        self._build_views()
        self.refresh()

    # ------------------------------------------------------------ 视图骨架
    def _build_views(self):
        # 列表视图
        self._list_frame = ttk.Frame(self, padding=theme.px(10))
        self._list_frame.place(x=0, y=0, relwidth=1, relheight=1)

        # 详情视图：可滚动容器
        self._detail_frame = ttk.Frame(self, padding=theme.px(10))
        self._detail_canvas = tk.Canvas(self._detail_frame, bg=C.CARD, highlightthickness=0)
        self._detail_vbar = ttk.Scrollbar(self._detail_frame, orient="vertical",
                                          command=self._detail_canvas.yview)
        self._detail_canvas.configure(yscrollcommand=self._detail_vbar.set)
        self._detail_inner = ttk.Frame(self._detail_canvas, padding=theme.px(10))
        self._detail_window = self._detail_canvas.create_window(
            (0, 0), window=self._detail_inner, anchor="nw"
        )
        self._detail_inner.bind(
            "<Configure>", lambda _e: self._detail_canvas.configure(
                scrollregion=self._detail_canvas.bbox("all")
            )
        )
        self._detail_canvas.bind(
            "<Configure>",
            lambda e: self._detail_canvas.itemconfigure(self._detail_window, width=e.width),
        )
        self._detail_canvas.pack(side="left", fill="both", expand=True)
        self._detail_vbar.pack(side="right", fill="y")

        self._build_list()

    def _show_list(self):
        self._detail_frame.place_forget()
        self._list_frame.place(x=0, y=0, relwidth=1, relheight=1)
        self._detail_key = None
        if self._page_ctx is not None:
            self._page_ctx.drop()
            self._page_ctx = None
        self.accel_pages = []
        self.refresh()

    def _show_detail(self, key):
        self._list_frame.place_forget()
        self._detail_frame.place(x=0, y=0, relwidth=1, relheight=1)
        self._detail_key = key
        self._build_detail()

    # ------------------------------------------------------------ 列表视图
    def _build_list(self):
        tk.Label(
            self._list_frame,
            text="组件中心",
            bg=C.CARD,
            fg=C.TEXT,
            font=theme.font(13, True),
        ).pack(anchor="w")
        tk.Label(
            self._list_frame,
            text="开关在卡片上，开启 / 关闭即时保存生效；点击卡片进入详细配置（含扫描路径、AI、导出等）。",
            bg=C.CARD,
            fg=C.TEXT_DIM,
            font=theme.font(9),
        ).pack(anchor="w", pady=(2, theme.px(12)))

        # —— 卡片列表：完全按 plugins 目录里的 manifest 生成 ——
        config = settings.load_config()
        self._cards = {}
        for plugin in plugins_host.plugins():
            section = config.get(plugin.section) or {}
            enabled = bool(section.get("enabled", False))
            var_enabled = tk.BooleanVar(value=enabled)
            status_var = tk.StringVar(value="-")
            switch = ToggleSwitch(
                self._list_frame, enabled,
                on_change=lambda value, pid=plugin.id: self._plugin_switch(pid, value),
            )
            self._component_card(
                plugin.icon or "🧩", plugin.name, plugin.summary,
                switch, status_var,
                lambda pid=plugin.id: self._show_detail(pid),
            )
            self._cards[plugin.id] = {
                "plugin": plugin,
                "switch": switch,
                "var_enabled": var_enabled,
                "status": status_var,
            }
            # 兼容旧名字（托盘/脚本仍按这套命名取）
            legacy = _DETAIL_SUFFIX.get(plugin.id) or plugin.manager_key
            if legacy:
                setattr(self, "switch_%s" % legacy, switch)
                setattr(self, "var_%s_enabled" % legacy, var_enabled)
                setattr(self, "var_%s_status" % legacy, status_var)

        for plugin_id, message in plugins_host.errors():
            tk.Label(
                self._list_frame,
                text="组件 %s 加载失败：%s" % (plugin_id, message),
                bg=C.CARD, fg=C.WARN, font=theme.font(9), anchor="w",
            ).pack(fill="x", pady=(0, theme.px(6)))

    def _component_card(self, icon, title, desc, switch, status_var, command):
        """一张可点击的组件卡片（点击整卡进入详情；开关在卡片内右上角）。"""
        card = tk.Frame(
            self._list_frame, bg=C.BUTTON, cursor="hand2",
            highlightbackground=C.BORDER, highlightthickness=1, bd=0,
        )
        card.pack(fill="x", pady=(0, theme.px(10)))

        head = tk.Frame(card, bg=C.BUTTON)
        head.pack(fill="x", pady=(theme.px(6), 0), padx=theme.px(10))
        tk.Label(
            head, text="%s %s" % (icon, title),
            bg=C.BUTTON, fg=C.TEXT, font=theme.font(11, True),
        ).pack(side="left")
        switch.configure(bg=C.BUTTON)
        switch.pack(in_=head, side="right")

        tk.Label(
            card, text=desc, bg=C.BUTTON, fg=C.TEXT_DIM,
            font=theme.font(9), justify="left", anchor="w",
        ).pack(fill="x", padx=theme.px(10), pady=(theme.px(4), 0))

        tk.Label(
            card, textvariable=status_var, bg=C.BUTTON, fg=C.TEXT_MUTED,
            font=theme.font(9), justify="left", anchor="w",
        ).pack(fill="x", padx=theme.px(10), pady=(theme.px(4), theme.px(8)))

        # 点击卡片任意处进入详情（开关除外，开关已自行处理点击）
        self._bind_card_click(card, command)

    def _bind_card_click(self, widget, command):
        for child in widget.winfo_children():
            if isinstance(child, ToggleSwitch):
                continue
            child.bind("<Button-1>", lambda _e: command())
            self._bind_card_click(child, command)

    # ------------------------------------------------------------ 详情视图
    def _build_detail(self):
        for child in self._detail_inner.winfo_children():
            child.destroy()
        if self._page_ctx is not None:
            self._page_ctx.drop()
            self._page_ctx = None
        self.accel_pages = []

        key = self._detail_key
        plugin = plugins_host.get(key)
        page = None
        if plugin is not None:
            try:
                page = plugin_page.build_page(plugin, self._detail_inner,
                                              app=self.app, host=self)
            except Exception as exc:  # noqa: BLE001 界面模块坏了不能把整页带崩
                self._detail_error(plugin, exc)
                self._bind_wheel_recursive(self._detail_inner)
                self._detail_canvas.yview_moveto(0)
                return
        if page is None:
            self._build_generic_detail(plugin)
        else:
            self._page_ctx = page
            if plugin.detail == "accel":
                self.accel_pages = [page]
        self._bind_wheel_recursive(self._detail_inner)
        self._detail_canvas.yview_moveto(0)

    def _detail_error(self, plugin, exc):
        tk.Label(
            self._detail_inner, text="%s 的界面加载失败" % (plugin.icon or "🧩"),
            bg=C.CARD, fg=C.WARN, font=theme.font(12, True),
        ).pack(anchor="w")
        tk.Label(
            self._detail_inner, text=plugin.name, bg=C.CARD, fg=C.TEXT,
            font=theme.font(9),
        ).pack(anchor="w", pady=(2, theme.px(8)))
        tk.Label(
            self._detail_inner, text="%s: %s" % (type(exc).__name__, exc),
            bg=C.CARD, fg=C.TEXT_DIM, font=theme.font(9),
            justify="left", wraplength=520,
        ).pack(anchor="w")

    def _build_generic_detail(self, plugin):
        """没有专属界面的组件：只显示 manifest 里的声明信息。"""
        if plugin is None:
            tk.Label(self._detail_inner, text="未知组件", bg=C.CARD, fg=C.TEXT,
                     font=theme.font(12, True)).pack(anchor="w")
            tk.Label(self._detail_inner, text="组件目录已被移除或 manifest 无效。",
                     bg=C.CARD, fg=C.TEXT_DIM, font=theme.font(9)).pack(anchor="w",
                                                                      pady=(2, theme.px(10)))
            return
        tk.Label(self._detail_inner, text="%s %s" % (plugin.icon, plugin.name),
                 bg=C.CARD, fg=C.TEXT, font=theme.font(12, True)).pack(anchor="w")
        tk.Label(self._detail_inner, text=plugin.summary or "（该组件没有声明简介）",
                 bg=C.CARD, fg=C.TEXT_DIM, font=theme.font(9), justify="left",
                 wraplength=520).pack(anchor="w", pady=(2, theme.px(10)))
        rows = [
            ("组件 id", plugin.id),
            ("版本", plugin.version or "-"),
            ("分类", plugin.category or "-"),
            ("配置段", plugin.section),
            ("界面模块", plugin.ui_spec() or "（无，使用本页显示声明信息）"),
            ("权限声明", "、".join(plugin.permissions) or "无"),
            ("独占资源", "、".join(plugin.exclusive) or "无"),
        ]
        for label, value in rows:
            row = ttk.Frame(self._detail_inner)
            row.pack(fill="x", pady=(0, theme.px(2)))
            ttk.Label(row, text="%s：" % label, foreground=C.TEXT_DIM).pack(side="left")
            ttk.Label(row, text=value).pack(side="left")
        ttk.Button(self._detail_inner, text="← 返回组件列表",
                   command=self._show_list).pack(anchor="w", pady=(theme.px(10), 0))

    def _bind_wheel_recursive(self, widget):
        widget.bind("<MouseWheel>",
                    lambda e: self._detail_canvas.yview_scroll(int(-e.delta / 120), "units"))
        for child in widget.winfo_children():
            self._bind_wheel_recursive(child)

    # ------------------------------------------------------------ 开关联动（即时保存）
    def _plugin_switch(self, plugin_id, value):
        """任意组件的开关回调：先同步自身变量，再按组件 id 保存并应用。"""
        card = getattr(self, "_cards", {}).get(plugin_id)
        if card is not None:
            card["var_enabled"].set(value)
        self._apply_enabled(plugin_id, value)

    def _space_switch(self, value):
        self._plugin_switch("space_watch", value)

    def _shelf_switch(self, value):
        self._plugin_switch("shelf", value)

    def _github_switch(self, value):
        self._plugin_switch("github_accel", value)

    def _steam_switch(self, value):
        self._plugin_switch("steam_accel", value)

    def _apply_enabled(self, section_key, value):
        config = settings.load_config()
        section = config.get(section_key)
        if section is None:
            messagebox.showerror("保存失败", "配置里没有 %s 这一段" % section_key, parent=self)
            return
        section["enabled"] = bool(value)
        if not settings.save_config(config):
            messagebox.showerror("保存失败", "无法写入配置文件", parent=self)
            return
        if self.app is not None and hasattr(self.app, "apply_component_config"):
            self.app.apply_component_config()
        self._update_status_texts()
        if self.app is not None:
            self.app.set_status("%s 已%s" % (self._section_name(section_key),
                                            "启用" if value else "停用"))

    # ------------------------------------------------------------ 数据
    def refresh(self):
        config = settings.load_config()
        for plugin_id, card in getattr(self, "_cards", {}).items():
            enabled = bool((config.get(card["plugin"].section) or {}).get("enabled", False))
            card["switch"].set(enabled)
            card["var_enabled"].set(enabled)
            detail_switch = None
            if self._page_ctx is not None and self._page_ctx.id == plugin_id:
                detail_switch = getattr(self._page_ctx, "enabled_switch", None)
            if detail_switch is None:
                suffix = _DETAIL_SUFFIX.get(plugin_id) or card["plugin"].manager_key or plugin_id
                detail_switch = getattr(self, "switch_%s_d" % suffix, None)
            if detail_switch is not None:
                detail_switch.set(enabled)
        self._update_status_texts()

    def on_show(self):
        self.refresh()

    def _update_status_texts(self):
        config = settings.load_config()
        for plugin_id, card in getattr(self, "_cards", {}).items():
            section = config.get(card["plugin"].section) or {}
            try:
                card["status"].set(self._status_text_for(card["plugin"], section))
            except Exception:  # noqa: BLE001
                card["status"].set("-")
        if self._page_ctx is not None:
            self._page_ctx.refresh_status()

    def _status_text_for(self, plugin, section):
        """卡片状态行：按 manifest 的 statusKind 选渲染器，未知类型只报启用状态。"""
        enabled = bool(section.get("enabled", False))
        if not enabled:
            return "已停用（开关已关闭）"
        kind = plugin.status_kind
        if kind == "space":
            return "运行中 · 阈值 %s GB / 每 %s 分钟检查" % (
                section.get("thresholdGB", 15), section.get("intervalMinutes", 30)
            )
        if kind == "shelf":
            roots = section.get("roots", [])
            if not roots:
                return "未配置扫描路径 —— 点击卡片进入配置添加路径"
            manager = self._component_manager(plugin)
            if manager is not None and hasattr(manager, "windows"):
                tray = "托盘已挂载" if manager.tray.available else "无托盘（未装 pystray）"
                return "运行中 · %d 个目录窗口 · %s" % (len(manager.windows), tray)
            return "运行中 · 配置 %d 个扫描目录" % len(roots)
        if kind == "accel":
            key = plugin.manager_key or plugin.id
            entries = net_accel.accel_status(key)
            refresh = section.get("refreshMinutes", 10)
            mode_label = _MODE_LABELS.get(str(section.get("mode", "direct")), "直连 IP")
            if entries:
                return "%s · 已加速 %d 个域名 · 每 %d 分钟重测" % (
                    mode_label, len(entries), refresh)
            return "%s · 校验中…" % mode_label
        return "已启用"

    def _component_manager(self, plugin):
        """取插件的后台对象（宿主按组件 id 存着）。"""
        if self.app is None:
            return None
        components = getattr(self.app, "components", None)
        if isinstance(components, dict) and plugin.id in components:
            return components[plugin.id]
        legacy = {"space_watch": "monitor", "shelf": "shelf",
                  "github_accel": "github_accel", "steam_accel": "steam_accel"}
        return getattr(self.app, legacy.get(plugin.id, ""), None)

    def _section_name(self, section_key):
        plugin = plugins_host.get(section_key)
        if plugin is not None:
            return plugin.name
        return {"space_watch": "后台低空间预警", "shelf": "项目便签",
                "github_accel": "GitHub 加速", "steam_accel": "Steam 商城加速"}.get(
            section_key, section_key)

    # ------------------------------------------------------------ 兼容入口
    def _accel_offer_takeover(self, error_text):
        """443 被 FastGithub 占着时：问一句，确认后关掉它由本工具接管。

        详情页没打开时（从卡片开关触发）没有页面上下文，传 None 仍能弹框。
        """
        from gui import accel_ui

        page = None
        for candidate in self.accel_pages:
            if candidate.plugin.detail == "accel":
                page = candidate
                break
        if page is None and self._page_ctx is not None \
                and self._page_ctx.plugin.detail == "accel":
            page = self._page_ctx
        return accel_ui.offer_takeover(page, error_text)

    def _update_accel_detail_status(self, key):
        """兼容旧调用：刷新当前打开的加速页状态。"""
        if self._page_ctx is not None and self._page_ctx.id == key:
            self._page_ctx.refresh_status()
