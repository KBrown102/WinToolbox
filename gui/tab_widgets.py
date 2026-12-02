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

from PIL import Image, ImageTk

from gui import theme
from gui.theme import C
from gui.base import BaseTab
from gui.toggle_switch import ToggleSwitch
from gui import plugin_page
from modules import net_accel, settings, plugins_host

_MODE_LABELS = {"direct": "直连 IP", "relay": "分片转发", "ca": "证书模式"}

# 组件卡片图标块的底色：按 manifest 的 category 取（太亮的底色会和暖白字形打架）
_TILE_TINT = {"系统": "#2d4e84", "网络": "#1f4f5e", "桌面": "#52482a"}
_TILE_TINT_DEFAULT = "#33456b"


class _RoundedCard(tk.Frame):
    """圆角卡片容器：底层画圆角底和描边，内容放在 self.body。

    不用 GlassFrame 是因为它按场景坐标裁背景，只对窗口一级子控件成立；
    这里的卡片是页面里的二级控件，直接用同底色圆角图就能得到干净的圆角。
    """

    def __init__(self, master, fill=C.CARD_ALT, radius=12, page_bg=C.CARD):
        super().__init__(master, bg=page_bg, bd=0, highlightthickness=0)
        self._fill = fill
        self._border = C.BORDER
        self._radius = theme.px(radius)
        self._page_bg = page_bg
        self._photo = None
        self._hover = False
        self._canvas = tk.Canvas(self, bg=page_bg, highlightthickness=0, bd=0)
        self._canvas.place(x=0, y=0, relwidth=1, relheight=1)
        inset = theme.px(4)
        self.body = tk.Frame(self, bg=fill)
        self.body.place(
            x=inset, y=inset,
            relwidth=1, width=-2 * inset,
            relheight=1, height=-2 * inset,
        )
        self.bind("<Configure>", lambda _e: self._schedule())

    def _schedule(self, delay=40):
        self.after(delay, self._render)

    def _render(self):
        width, height = self.winfo_width(), self.winfo_height()
        if width <= theme.px(10) or height <= theme.px(10):
            return
        image = theme.rounded_image(
            (width, height), radius=self._radius,
            fill=self._fill, border=None, highlight=False,
            fill_alpha=226 if self._hover else 208,
        )
        self._photo = ImageTk.PhotoImage(image, master=self)
        self._canvas.delete("all")
        self._canvas.create_image(0, 0, image=self._photo, anchor="nw")

    def set_hover(self, on):
        on = bool(on)
        if on == self._hover:
            return
        self._hover = on
        self._render()

    def _apply_bg(self, widget, color):
        for child in [widget] + self._all_children(widget):
            try:
                child.configure(bg=color)
            except tk.TclError:
                pass

    def _all_children(self, widget):
        found = []
        for child in widget.winfo_children():
            found.append(child)
            found.extend(self._all_children(child))
        return found

    def pointer_inside(self):
        left, top = self.winfo_rootx(), self.winfo_rooty()
        x, y = self.winfo_pointerxy()
        return (left <= x < left + self.winfo_width()
                and top <= y < top + self.winfo_height())


class _IconTile(tk.Canvas):
    """组件图标块：圆角色块 + 单色字形，代替把 emoji 直接写进标题。"""

    def __init__(self, master, glyph, size, tint, bg):
        size = theme.px(size)
        super().__init__(master, width=size, height=size, bg=bg,
                         highlightthickness=0, bd=0)
        self._glyph = glyph or "▣"
        self._tint = tint
        self._glyph_size = max(11, int(size / 2.0))
        self._photo = None
        self.bind("<Configure>", lambda _e: self._render())

    def _render(self):
        width = max(theme.px(24), self.winfo_width())
        height = max(theme.px(24), self.winfo_height())
        image = theme.rounded_image(
            (width, height), radius=theme.px(10), fill=self._tint, highlight=False,
        )
        self._photo = ImageTk.PhotoImage(image, master=self)
        self.delete("all")
        self.create_image(0, 0, image=self._photo, anchor="nw")
        self.create_text(
            width // 2, height // 2, text=self._glyph,
            font=("Segoe UI Emoji", self._glyph_size), fill="#dbe4f3",
        )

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
        self._count_var = tk.StringVar(value="")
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
        head = tk.Frame(self._list_frame, bg=C.CARD)
        head.pack(fill="x")
        tk.Label(
            head, text="组件中心", bg=C.CARD, fg=C.TEXT,
            font=theme.font(14, True),
        ).pack(side="left")
        tk.Label(
            head, textvariable=self._count_var, bg=C.CARD, fg=C.TEXT_MUTED,
            font=theme.font(9),
        ).pack(side="right", pady=(theme.px(4), 0))
        tk.Label(
            self._list_frame,
            text="开关即时生效，状态写进 config.json；点卡片进入配置（扫描路径、加速模式、覆写轮数）。",
            bg=C.CARD, fg=C.TEXT_DIM, font=theme.font(9),
            anchor="w", justify="left",
        ).pack(fill="x", pady=(theme.px(2), theme.px(10)))

        # —— 卡片网格：第一个组件横跨整行做主卡，其余两列平铺 ——
        self._grid = tk.Frame(self._list_frame, bg=C.CARD)
        self._grid.pack(fill="both", expand=True)
        for column in range(2):
            self._grid.columnconfigure(column, weight=1, uniform="widget")
        self._grid.rowconfigure(0, minsize=theme.px(150))
        self._grid.rowconfigure(1, minsize=theme.px(150))
        self._grid.rowconfigure(2, minsize=theme.px(150))

        config = settings.load_config()
        self._cards = {}
        for index, plugin in enumerate(plugins_host.plugins()):
            section = config.get(plugin.section) or {}
            enabled = bool(section.get("enabled", False))
            var_enabled = tk.BooleanVar(value=enabled)
            status_var = tk.StringVar(value="-")
            primary = index == 0
            if primary:
                row, column, span = 0, 0, 2
            else:
                row = 1 + (index - 1) // 2
                column = (index - 1) % 2
                span = 1
            card = self._component_card(plugin, enabled, var_enabled, status_var,
                                        primary, row, column, span)
            switch = card["switch"]
            card["plugin"] = plugin
            self._cards[plugin.id] = card
            # 兼容旧名字（托盘/脚本仍按这套命名取）
            legacy = _DETAIL_SUFFIX.get(plugin.id) or plugin.manager_key
            if legacy:
                setattr(self, "switch_%s" % legacy, switch)
                setattr(self, "var_%s_enabled" % legacy, var_enabled)
                setattr(self, "var_%s_status" % legacy, status_var)

        tk.Label(
            self._list_frame,
            text="关掉加速开关会移除 hosts 里对应段；关掉文件粉碎会删除右键菜单。"
                 "开关状态存在 config.json，重启后保持。",
            bg=C.CARD, fg=C.TEXT_MUTED, font=theme.font(9),
            anchor="w", justify="left", wraplength=theme.px(760),
        ).pack(fill="x", pady=(theme.px(2), 0))

        for plugin_id, message in plugins_host.errors():
            tk.Label(
                self._list_frame,
                text="组件 %s 加载失败：%s" % (plugin_id, message),
                bg=C.CARD, fg=C.WARN, font=theme.font(9), anchor="w",
            ).pack(fill="x", pady=(0, theme.px(6)))

        self._grid_rows = max(1, 1 + (len(self._cards) - 1 + 1) // 2)
        self._list_frame.bind("<Configure>", self._fit_rows)

    def _fit_rows(self, event):
        """按可用高度调卡片行高，窗口变矮时不把最后一行切掉。"""
        avail = event.height - theme.px(92)
        height = avail // self._grid_rows - theme.px(12)
        height = max(theme.px(108), min(theme.px(152), height))
        if height == getattr(self, "_row_h", None):
            return
        self._row_h = height
        for index in range(self._grid_rows):
            self._grid.rowconfigure(index, minsize=height)

    def _component_card(self, plugin, enabled, var_enabled, status_var,
                        primary, row, column, span):
        """矩形组件卡片：图标块 + 名称 + 状态 + 行内开关，整卡点击进详情。

        开关直接挂在卡片自己的头部框架里（不要再 pack(in_=...) 塞进别的容器，
        那样 Tk 会接受命令但控件不上屏，实测几何 1×1）。
        """
        fill = C.CARD_ALT
        card = _RoundedCard(self._grid, fill=fill)
        card.grid(row=row, column=column, columnspan=span, sticky="nsew",
                  padx=theme.px(6), pady=theme.px(6))

        top = tk.Frame(card.body, bg=fill)
        top.pack(fill="x", padx=theme.px(14), pady=(theme.px(10), 0))
        switch = ToggleSwitch(
            top, enabled,
            on_change=lambda value, pid=plugin.id: self._plugin_switch(pid, value),
        )
        switch.configure(bg=fill)
        switch.pack(side="right", padx=(theme.px(8), 0))
        tile = _IconTile(
            top, plugin.icon or "▣",
            size=52 if primary else 38,
            tint=_TILE_TINT.get(plugin.category, _TILE_TINT_DEFAULT),
            bg=fill,
        )
        tile.pack(side="left")

        info = tk.Frame(top, bg=fill)
        info.pack(side="left", fill="x", expand=True, padx=(theme.px(12), 0))
        name_row = tk.Frame(info, bg=fill)
        name_row.pack(fill="x", pady=(theme.px(2) if primary else 0, 0))
        tk.Label(
            name_row, text=plugin.name, bg=fill, fg=C.TEXT,
            font=theme.font(14 if primary else 11, True),
        ).pack(side="left")
        if plugin.category:
            tk.Label(
                name_row, text="· " + plugin.category, bg=fill, fg=C.TEXT_MUTED,
                font=theme.font(8),
            ).pack(side="left", padx=(theme.px(8), 0),
                   pady=(theme.px(4), 0))

        desc = tk.Label(
            card.body, text=plugin.summary or "（没有声明简介）",
            bg=fill, fg=C.TEXT_DIM, font=theme.font(9),
            justify="left", anchor="w", wraplength=theme.px(300),
        )
        desc.pack(fill="x", padx=theme.px(14), pady=(theme.px(6), 0))

        foot = tk.Frame(card.body, bg=fill)
        foot.pack(side="bottom", fill="x", padx=theme.px(14), pady=(0, theme.px(6)))
        link = tk.Label(
            foot, text="打开配置 ›", bg=fill, fg=C.TEXT_MUTED,
            font=theme.font(9), cursor="hand2",
        )
        link.pack(side="right")
        dot = tk.Canvas(
            foot, width=theme.px(8), height=theme.px(8), bg=fill,
            highlightthickness=0, bd=0,
        )
        dot_item = dot.create_oval(
            theme.px(1), theme.px(1), theme.px(7), theme.px(7),
            fill=C.OK, outline="",
        )
        dot.pack(side="left", pady=(theme.px(1), 0))
        status = tk.Label(
            foot, textvariable=status_var, bg=fill, fg=C.TEXT_MUTED,
            font=theme.font(9), anchor="w", justify="left",
            wraplength=theme.px(200),
        )
        status.pack(side="left", padx=(theme.px(6), theme.px(8)))

        def open_detail():
            self._show_detail(plugin.id)

        link.bind("<Button-1>", lambda _e: open_detail())
        link.bind("<Enter>", lambda _e: link.configure(fg=C.ACCENT))
        link.bind("<Leave>", lambda _e: link.configure(fg=C.TEXT_MUTED))

        card.bind("<Configure>", lambda e: self._fit_card_text(e, desc, status))
        self._bind_card_click(card.body, open_detail)
        self._bind_hover(card)
        for widget in (card, card.body):
            widget.configure(cursor="hand2")
        self._set_cursor(card.body, "hand2", skip=(switch,))
        switch.configure(cursor="hand2")
        return {
            "switch": switch,
            "status": status_var,
            "var_enabled": var_enabled,
            "dot": (dot, dot_item),
            "card": card,
            "link": link,
        }

    def _fit_card_text(self, event, desc, status):
        width = max(theme.px(120), event.width - theme.px(36))
        desc.configure(wraplength=width)
        status.configure(wraplength=max(theme.px(120), width - theme.px(96)))

    def _set_cursor(self, widget, cursor, skip=()):
        for child in widget.winfo_children():
            if child in skip:
                continue
            try:
                child.configure(cursor=cursor)
            except tk.TclError:
                pass
            self._set_cursor(child, cursor, skip=skip)

    def _bind_hover(self, card):
        """整卡悬停：底色提亮、描边转强调色；指针在卡片内移动时不闪。"""
        def enter(_event=None):
            card.set_hover(True)

        def leave(_event=None):
            card.after(40, lambda: card.set_hover(card.pointer_inside()))

        for widget in [card, card.body] + self._descendants(card.body):
            widget.bind("<Enter>", enter, add="+")
            widget.bind("<Leave>", leave, add="+")

    def _descendants(self, widget):
        found = []
        for child in widget.winfo_children():
            found.append(child)
            found.extend(self._descendants(child))
        return found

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
        enabled_count = 0
        cards = getattr(self, "_cards", {})
        for plugin_id, card in cards.items():
            section = config.get(card["plugin"].section) or {}
            enabled = bool(section.get("enabled", False))
            enabled_count += 1 if enabled else 0
            try:
                card["status"].set(self._status_text_for(card["plugin"], section))
            except Exception:  # noqa: BLE001
                card["status"].set("-")
            dot, dot_item = card["dot"]
            dot.itemconfigure(dot_item, fill=C.OK if enabled else "#3d4c68")
        if cards:
            self._count_var.set("%d / %d 已启用" % (enabled_count, len(cards)))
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
