# -*- coding: utf-8 -*-
"""项目便签的组件界面：扫描路径、间隔、AI 介绍、导出与贴角。"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from gui import theme
from gui.theme import C
from gui.toggle_switch import ToggleSwitch


def build(page):
    _header(page)
    _enable_row(page)
    _status_row(page)
    _hint_label(page)
    _roots_box(page)
    _interval_row(page)
    _ai_box(page)
    _export_box(page)
    ttk.Button(page.container, text="保存并应用",
               command=lambda: _save(page)).pack(anchor="w", pady=(theme.px(12), 0))
    page.on_refresh(lambda: refresh_status(page))
    refresh_status(page)


def _header(page):
    plugin = page.plugin
    tk.Label(page.container, text="%s %s" % (plugin.icon or "🧩", plugin.name),
             bg=C.CARD, fg=C.TEXT, font=theme.font(12, True)).pack(anchor="w")
    tk.Label(page.container,
             text=plugin.detail_desc or plugin.summary or "",
             bg=C.CARD, fg=C.TEXT_DIM, font=theme.font(9), justify="left",
             wraplength=470).pack(anchor="w", pady=(2, theme.px(10)))
    if not page.standalone and page.host is not None and hasattr(page.host, "_show_list"):
        ttk.Button(page.container, text="← 返回组件列表",
                   command=page.host._show_list).pack(anchor="w", pady=(0, theme.px(10)))


def _enable_row(page):
    head = ttk.Frame(page.container)
    head.pack(fill="x", pady=(0, 4))
    ttk.Label(head, text="启用项目便签").pack(side="left")
    switch = ToggleSwitch(head, bool(page.section_config().get("enabled", False)),
                          on_change=lambda value: _set_enabled(page, value))
    switch.pack(side="right")
    page.set_enabled_switch(switch)


def _status_row(page):
    status = ttk.Frame(page.container)
    status.pack(fill="x", pady=(2, 0))
    var = page.var("status", "-")
    ttk.Label(status, textvariable=var).pack(side="left")


def _hint_label(page):
    page.hint = ttk.Label(page.container, text="", foreground=C.WARN)
    page.hint.pack(anchor="w", pady=(6, 2))


def _roots_box(page):
    config = page.section_config()
    ttk.Label(page.container,
              text="扫描路径（每个目录一张便签，其子文件夹为项目卡片）：").pack(
        anchor="w", pady=(6, 2))
    row = ttk.Frame(page.container)
    row.pack(fill="x")
    list_frame = ttk.Frame(row)
    list_frame.pack(side="left", fill="both", expand=True)
    listbox = tk.Listbox(list_frame, height=5, selectmode="extended",
                         bg=C.INPUT, fg=C.TEXT, highlightthickness=0)
    scroll = ttk.Scrollbar(list_frame, orient="vertical", command=listbox.yview)
    listbox.configure(yscrollcommand=scroll.set)
    listbox.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    for root in config.get("roots", []):
        listbox.insert("end", root)
    page.roots_list = listbox

    buttons = ttk.Frame(row)
    buttons.pack(side="left", padx=(8, 0))
    ttk.Button(buttons, text="添加路径…",
               command=lambda: _add_root(page)).pack(fill="x", pady=2)
    ttk.Button(buttons, text="移除所选",
               command=lambda: _remove_roots(page)).pack(fill="x", pady=2)


def _interval_row(page):
    controls = ttk.Frame(page.container)
    controls.pack(fill="x", pady=(6, 0))
    ttk.Label(controls, text="自动扫描间隔（分钟）：").pack(side="left")
    page.var("interval", str(page.section_config().get("intervalMinutes", 60)))
    ttk.Entry(controls, textvariable=page.get_var("interval"), width=6).pack(
        side="left", padx=(0, 12))
    ttk.Button(controls, text="立即刷新便签",
               command=lambda: _refresh_now(page)).pack(side="left")


def _ai_box(page):
    config = page.section_config()
    ai_box = ttk.LabelFrame(page.container,
                            text="AI 介绍与完成度（可选，OpenAI 兼容接口）", padding=8)
    ai_box.pack(fill="x", pady=(8, 0))
    ai_head = ttk.Frame(ai_box)
    ai_head.pack(fill="x")
    ttk.Label(ai_head, text="启用后扫描时调用接口生成介绍与完成度，失败自动回退本地启发式",
              foreground=C.TEXT_DIM).pack(side="left")
    page.var("ai_enabled", bool(config.get("aiEnabled", False)), kind="bool")
    page.ai_switch = ToggleSwitch(
        ai_box, bool(config.get("aiEnabled", False)),
        on_change=lambda value: page.get_var("ai_enabled").set(value),
    )
    page.ai_switch.configure(bg=C.CARD)
    page.ai_switch.pack(anchor="e")

    row = ttk.Frame(ai_box)
    row.pack(fill="x", pady=(4, 0))
    ttk.Label(row, text="端点：").pack(side="left")
    page.var("ai_endpoint", config.get("aiEndpoint", ""))
    ttk.Entry(row, textvariable=page.get_var("ai_endpoint")).pack(
        side="left", fill="x", expand=True)

    row = ttk.Frame(ai_box)
    row.pack(fill="x", pady=(4, 0))
    ttk.Label(row, text="模型：").pack(side="left")
    page.var("ai_model", config.get("aiModel", ""))
    ttk.Entry(row, textvariable=page.get_var("ai_model"), width=24).pack(
        side="left", padx=(0, 12))
    ttk.Label(row, text="Key：").pack(side="left")
    page.var("ai_key", config.get("aiKey", ""))
    ttk.Entry(row, textvariable=page.get_var("ai_key"), width=30, show="*").pack(side="left")

    row = ttk.Frame(ai_box)
    row.pack(fill="x", pady=(4, 0))
    page.var("ai_json", bool(config.get("aiJsonMode", True)), kind="bool")
    ttk.Checkbutton(row, text="使用 JSON 响应模式（部分本地模型需关闭）",
                    variable=page.get_var("ai_json")).pack(side="left")


def _export_box(page):
    config = page.section_config()
    box = ttk.Frame(page.container)
    box.pack(fill="x", pady=(8, 0))
    ttk.Label(box, text="自动导出清单到（留空 = 不自动导出）：").pack(anchor="w")
    row = ttk.Frame(box)
    row.pack(fill="x", pady=(2, 0))
    page.var("export", config.get("autoExportPath", ""))
    ttk.Entry(row, textvariable=page.get_var("export")).pack(side="left", fill="x", expand=True)
    ttk.Button(row, text="导出当前清单…",
               command=lambda: _export_now(page)).pack(side="left", padx=(8, 0))

    dock_row = ttk.Frame(page.container)
    dock_row.pack(fill="x", pady=(6, 0))
    page.var("dock", bool(config.get("dockCorner", False)), kind="bool")
    ttk.Checkbutton(dock_row, text="扫描后把便签窗口贴到屏幕右下角",
                    variable=page.get_var("dock")).pack(side="left")


# ---------------------------------------------------------------- 状态
def refresh_status(page):
    var = page.get_var("status")
    if var is None:
        return
    manager = page.manager()
    if manager is not None and hasattr(manager, "windows"):
        try:
            tray = "托盘已挂载" if manager.tray.available else "无托盘（未装 pystray）"
            var.set("当前 %d 个目录窗口 · %s" % (len(manager.windows), tray))
        except Exception:  # noqa: BLE001
            var.set("当前 %d 个目录窗口" % len(getattr(manager, "windows", [])))
    else:
        var.set("未启动")
    hint = getattr(page, "hint", None)
    if hint is not None:
        roots = page.section_config().get("roots", [])
        if roots:
            hint.configure(foreground=C.TEXT_MUTED,
                           text="已配置 %d 个扫描路径，便签按间隔自动刷新。" % len(roots))
        else:
            hint.configure(foreground=C.WARN,
                           text="尚未配置扫描路径，项目便签不会启动。请先添加至少一个项目根目录。")


# ---------------------------------------------------------------- 操作
def _set_enabled(page, value):
    if not page.update_section({"enabled": bool(value)}):
        messagebox.showerror("保存失败", "无法写入配置文件", parent=page.container)
        return
    page.apply()
    page.refresh_list()
    page.set_status("%s 已%s" % (page.name, "启用" if value else "停用"))


def _add_root(page):
    selected = filedialog.askdirectory(parent=page.container,
                                       title="选择项目根目录（其子文件夹为项目）")
    if not selected:
        return
    existing = list(page.roots_list.get(0, "end"))
    if selected not in existing:
        page.roots_list.insert("end", selected)
        _persist_roots(page)


def _remove_roots(page):
    for index in reversed(page.roots_list.curselection()):
        page.roots_list.delete(index)
    _persist_roots(page)


def _persist_roots(page):
    roots = list(page.roots_list.get(0, "end"))
    if not page.update_section({"roots": roots}):
        messagebox.showerror("保存失败", "无法写入配置文件", parent=page.container)
        return
    page.apply()
    page.refresh_list()
    page.set_status("扫描路径已保存并应用（%d 个目录）" % len(roots))


def _refresh_now(page):
    manager = page.manager()
    if manager is not None:
        try:
            manager.refresh()
        except Exception as exc:  # noqa: BLE001
            page.set_status("刷新失败：%s" % exc)


def _export_now(page):
    manager = page.manager()
    if manager is not None:
        try:
            manager.export_json()
        except Exception as exc:  # noqa: BLE001
            page.set_status("导出失败：%s" % exc)


def _save(page):
    interval_var = page.get_var("interval")
    try:
        interval = max(1, int(interval_var.get()))
    except (TypeError, ValueError):
        messagebox.showwarning("无效输入", "便签扫描间隔必须是整数（分钟）", parent=page.container)
        return
    switch = getattr(page, "enabled_switch", None)
    enabled = bool(switch.get()) if switch is not None else bool(
        page.section_config().get("enabled", False))
    ai_switch = getattr(page, "ai_switch", None)
    values = {
        "enabled": enabled,
        "roots": list(page.roots_list.get(0, "end")),
        "intervalMinutes": interval,
        "aiEnabled": bool(ai_switch.get()) if ai_switch is not None else False,
        "aiEndpoint": page.get_var("ai_endpoint").get().strip(),
        "aiModel": page.get_var("ai_model").get().strip(),
        "aiKey": page.get_var("ai_key").get().strip(),
        "aiJsonMode": bool(page.get_var("ai_json").get()),
        "autoExportPath": page.get_var("export").get().strip(),
        "dockCorner": bool(page.get_var("dock").get()),
    }
    if not page.update_section(values):
        messagebox.showerror("保存失败", "无法写入配置文件", parent=page.container)
        return
    page.apply()
    page.refresh_list()
    page.set_status("项目便签配置已保存并应用")
