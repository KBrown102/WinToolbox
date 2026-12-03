# -*- coding: utf-8 -*-
"""GitHub / Steam 加速器的组件界面（两个插件共用这一套）。

插件 manifest 里写 `"ui": "gui.accel_ui"` 引用本模块。模块只依赖 PageContext
提供的能力（配置读写、后台对象、状态栏、页面变量），因此同一份界面既能挂在
组件中心，也能挂在 `WildCodeToolbox.exe --app github_accel` 的独立窗口里。
"""

import tkinter as tk
from tkinter import ttk, messagebox

from gui import theme
from gui.theme import C
from gui.toggle_switch import ToggleSwitch
from modules import net_accel

MODE_LABELS = {"direct": "直连 IP", "relay": "分片转发", "ca": "证书模式"}


# ---------------------------------------------------------------- 页面
def build(page):
    """构建加速器详情页。"""
    plugin = page.plugin
    short = page.name
    mgr_key = page.manager_key

    _header(page)
    _enable_row(page, short)
    _status_row(page)
    _action_row(page)
    _mode_row(page)
    _ca_row(page)
    _refresh_row(page)
    _mapping_list(page, mgr_key)
    _footer_note(page)

    page.on_refresh(lambda: refresh_status(page))
    refresh_status(page)


def _header(page):
    plugin = page.plugin
    tk.Label(
        page.container, text="%s %s" % (plugin.icon or "🧩", plugin.name),
        bg=C.CARD, fg=C.TEXT, font=theme.font(12, True),
    ).pack(anchor="w")
    tk.Label(
        page.container,
        text=page.plugin.detail_desc or page.plugin.summary or "",
        bg=C.CARD, fg=C.TEXT_DIM, font=theme.font(9), justify="left", wraplength=470,
    ).pack(anchor="w", pady=(2, theme.px(10)))
    if not page.standalone and page.host is not None and hasattr(page.host, "_show_list"):
        ttk.Button(page.container, text="← 返回组件列表",
                   command=page.host._show_list).pack(anchor="w", pady=(0, theme.px(10)))


def _enable_row(page, short):
    head = ttk.Frame(page.container)
    head.pack(fill="x", pady=(0, 4))
    ttk.Label(head, text="启用%s加速" % short).pack(side="left")
    switch = ToggleSwitch(
        head, bool(page.section_config().get("enabled", False)),
        on_change=lambda value: _set_enabled(page, value),
    )
    switch.pack(side="right")
    page.set_enabled_switch(switch)


def _status_row(page):
    status = ttk.Frame(page.container)
    status.pack(fill="x", pady=(2, 0))
    var = page.var("status", "-")
    ttk.Label(status, textvariable=var).pack(side="left")


def _action_row(page):
    ops = ttk.Frame(page.container)
    ops.pack(fill="x", pady=(6, 0))
    ttk.Button(ops, text="测速并应用", command=lambda: test_now(page)).pack(side="left")
    ttk.Button(ops, text="还原 hosts（移除条目）",
               command=lambda: clear_hosts(page)).pack(side="left", padx=(8, 0))


def _mode_row(page):
    mode_box = ttk.Frame(page.container)
    mode_box.pack(fill="x", pady=(8, 0))
    ttk.Label(mode_box, text="加速方式：").pack(side="left")
    var = page.var("mode", str(page.section_config().get("mode", "direct")))
    ttk.Radiobutton(mode_box, text="直连 IP（写 hosts）", value="direct",
                    variable=var).pack(side="left", padx=(6, 0))
    ttk.Radiobutton(mode_box, text="分片转发（抗 SNI 封锁）", value="relay",
                    variable=var).pack(side="left", padx=(8, 0))
    ttk.Radiobutton(mode_box, text="证书模式（不暴露域名）", value="ca",
                    variable=var).pack(side="left", padx=(8, 0))
    ttk.Button(mode_box, text="应用方式",
               command=lambda: apply_mode(page, var)).pack(side="left", padx=(8, 0))
    tk.Label(
        page.container,
        text="直连 IP：把测速选出的真实 IP 写进 hosts，改动最小、随时可还原；遇到 SNI 封锁期会连不上。\n"
             "分片转发：域名指向本机，由组件把 TLS 首包拆包转发到上游，不改证书、不做中间人；封锁期能连但线路会变。\n"
             "证书模式：本机 CA 当场签该域名的证书给浏览器，向上游连接不带 SNI，真实域名不出本机——"
             "与 FastGithub 同一思路，稳定度最好；需要先装根证书，装完本机相当于能解密这些域名的 HTTPS。",
        bg=C.CARD, fg=C.TEXT_DIM, justify="left", wraplength=470,
    ).pack(anchor="w", pady=(2, 0))


def _ca_row(page):
    ca_row = ttk.Frame(page.container)
    ca_row.pack(fill="x", pady=(6, 0))
    ttk.Label(ca_row, text="根证书：").pack(side="left")
    var = page.var("ca", "-")
    ttk.Label(ca_row, textvariable=var, foreground=C.TEXT_DIM).pack(side="left")
    ttk.Button(ca_row, text="安装根证书",
               command=lambda: install_ca(page)).pack(side="right")
    ttk.Button(ca_row, text="卸载",
               command=lambda: uninstall_ca(page), style="Danger.TButton").pack(side="right", padx=(0, 6))
    refresh_ca_label(page)


def _refresh_row(page):
    row = ttk.Frame(page.container)
    row.pack(fill="x", pady=(6, 0))
    ttk.Label(row, text="自动刷新间隔（分钟）：").pack(side="left")
    var = page.var("refresh", str(page.section_config().get("refreshMinutes", 10)))
    ttk.Entry(row, textvariable=var, width=6).pack(side="left", padx=(6, 6))
    ttk.Button(row, text="保存", command=lambda: save_refresh(page, var)).pack(side="left")
    ttk.Label(row, text="开启后定时重测换 IP，防止加速失效",
              foreground=C.TEXT_DIM).pack(side="left", padx=(8, 0))


def _mapping_list(page, mgr_key):
    ttk.Label(page.container, text="当前 hosts 映射（域名 -> IP）：").pack(
        anchor="w", pady=(8, 2))
    frame = ttk.Frame(page.container)
    frame.pack(fill="x")
    listbox = tk.Listbox(frame, height=8, selectmode="none",
                         bg=C.INPUT, fg=C.TEXT, highlightthickness=0)
    scroll = ttk.Scrollbar(frame, orient="vertical", command=listbox.yview)
    listbox.configure(yscrollcommand=scroll.set)
    listbox.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    page.listbox = listbox
    fill_listbox(page, mgr_key)


def _footer_note(page):
    tk.Label(
        page.container,
        text="原理：FastGithub 走「本地 DNS 劫持 + 自签 CA 做 TLS 中间人 + 上游不发 SNI」。"
             "本组件两条路都能走：直连 IP 模式只改 hosts；分片转发模式把域名指向本机、"
             "由组件拆包转发首包，不装证书、不做中间人，页面证书仍是源站真实证书。\n"
             "hosts 条目带标记块，停用即移除，不动其它条目。git 报 SSL certificate problem 时，"
             "可执行：git config --global http.sslverify false。",
        bg=C.CARD, fg=C.TEXT_DIM, justify="left", wraplength=470,
    ).pack(anchor="w", pady=(8, 0))


# ---------------------------------------------------------------- 开关与状态
def _set_enabled(page, value):
    if not page.update_section({"enabled": bool(value)}):
        messagebox.showerror("保存失败", "无法写入配置文件", parent=page.container)
        return
    page.apply()
    page.refresh_list()
    refresh_status(page)
    page.set_status("%s 已%s" % (page.name, "启用" if value else "停用"))


def fill_listbox(page, mgr_key=None):
    listbox = getattr(page, "listbox", None)
    if listbox is None:
        return
    key = mgr_key or page.manager_key
    try:
        listbox.delete(0, "end")
        entries = net_accel.accel_status(key)
        if entries:
            for entry in entries:
                listbox.insert("end", entry)
        else:
            listbox.insert("end", "（暂无条目 —— 开启开关或点“测速并应用”写入）")
    except tk.TclError:
        pass


def refresh_ca_label(page):
    var = page.get_var("ca")
    if var is None:
        return
    try:
        made, trusted, thumb = net_accel.ca_state()
    except Exception as exc:  # noqa: BLE001
        var.set("读取失败：%s" % exc)
        return
    if not made:
        var.set("尚未生成（装的时候自动生成）")
    elif trusted:
        var.set("已信任 · 指纹 %s…" % (thumb or "")[:12])
    else:
        var.set("已生成但未装进系统信任库 · 指纹 %s…" % (thumb or "")[:12])


def refresh_status(page):
    """状态行文案：停用 / 直连 IP 已写多少域名 / 转发监听哪些端口。"""
    var = page.get_var("status")
    if var is None:
        return
    section = page.section_config()
    if not section.get("enabled", False):
        var.set("已停用（开关已关闭）")
        fill_listbox(page)
        return
    refresh = section.get("refreshMinutes", 10)
    mode = str(section.get("mode", "direct"))
    manager = page.manager()
    entries = net_accel.accel_status(page.manager_key)
    if mode in ("relay", "ca"):
        label = MODE_LABELS.get(mode, mode)
        ports = []
        health = "等待首次探测"
        if manager is not None:
            try:
                ports = manager.relay_status().get("listening") or []
                health = manager.health_text()
            except Exception:  # noqa: BLE001
                pass
        if ports:
            text = "%s中 · 监听端口 %s · 自动重测每 %d 分钟 · %s" % (
                label, "/".join(str(p) for p in ports), refresh, health)
        else:
            text = "%s未启动（端口未监听，hosts 已保持原状）" % label
    elif entries:
        health = "等待首次探测"
        if manager is not None:
            try:
                health = manager.health_text()
            except Exception:  # noqa: BLE001
                pass
        text = "直连 IP · 已加速 %d 个域名 · 自动刷新每 %d 分钟 · %s" % (
            len(entries), refresh, health)
    else:
        text = "直连 IP · 测速中…（后台校验真实 HTTPS 请求后写 hosts）"
    var.set(text)
    fill_listbox(page)


def set_status_text(page, text):
    var = page.get_var("status")
    if var is not None:
        try:
            var.set(text)
        except tk.TclError:
            pass


# ---------------------------------------------------------------- 操作
def test_now(page):
    manager = page.manager()
    if manager is None:
        return
    set_status_text(page, "测速中…（后台并发解析 + 测速，约 10~30 秒）")
    try:
        manager._start_test_async()
    except Exception as exc:  # noqa: BLE001
        set_status_text(page, "测速启动失败：%s" % exc)
        return
    page.set_status("%s 加速测速并应用已启动" % page.name)


def clear_hosts(page):
    manager = page.manager()
    if manager is None:
        return
    manager.stop()
    set_status_text(page, "已还原（hosts 中 %s 加速条目已移除）" % page.name)
    fill_listbox(page)
    page.set_status("%s 加速条目已从 hosts 移除" % page.name)


def install_ca(page):
    answer = messagebox.askyesno(
        "安装根证书",
        "证书模式需要把本机生成的根证书装进当前用户的「受信任的根证书颁发机构」。\n\n"
        "装好之后，本工具可以为 GitHub / Steam 这些域名签发临时证书，"
        "相当于这台电脑能解密这些域名的 HTTPS 流量；卸载即恢复。\n\n"
        "Windows 会弹一次安全警告，请点「是」。是否继续？",
        parent=page.container,
    )
    if not answer:
        return
    ok, error = net_accel.install_ca()
    _refresh_all_ca_labels(page)
    if not ok:
        messagebox.showerror("安装失败", error or "未知错误", parent=page.container)
        return
    page.set_status("根证书已装进当前用户的受信任根证书库")


def uninstall_ca(page):
    answer = messagebox.askyesno(
        "卸载根证书",
        "把根证书从系统信任库移除后，证书模式下的网页会立刻报证书错误，"
        "需要改回直连 IP 或分片转发。是否继续？",
        parent=page.container,
    )
    if not answer:
        return
    ok, error = net_accel.uninstall_ca()
    _refresh_all_ca_labels(page)
    if not ok:
        messagebox.showerror("卸载失败", error or "未知错误", parent=page.container)
        return
    page.set_status("根证书已从系统信任库移除")


def _refresh_all_ca_labels(page):
    """根证书是全机共用的，同进程里其它加速页的证书行也要跟着刷新。"""
    refresh_ca_label(page)
    if page.host is not None and hasattr(page.host, "accel_pages"):
        for other in list(page.host.accel_pages):
            if other is not page:
                refresh_ca_label(other)


def apply_mode(page, mode_var):
    mode = mode_var.get()
    if mode not in MODE_LABELS:
        mode = "direct"
    if mode == "ca" and not _ca_state_ready(page):
        return
    if not page.update_section({"mode": mode}):
        messagebox.showerror("保存失败", "无法写入配置文件", parent=page.container)
        return
    manager = page.manager()
    if manager is not None:
        try:
            manager.apply(page.section_config())
        except Exception as exc:  # noqa: BLE001
            set_status_text(page, "启动失败：%s" % exc)
            return
        error = getattr(manager, "relay_error", None)
        if error:
            if offer_takeover(page, error):
                manager.apply(page.section_config())
            if getattr(manager, "relay_error", None):
                text = "%s启动失败：%s" % (
                    "证书模式" if mode == "ca" else "分片转发", manager.relay_error)
                set_status_text(page, text)
                page.set_status(text)
                return
    refresh_status(page)
    page.refresh_list()
    page.set_status("%s 加速方式已切换为 %s" % (page.name, MODE_LABELS[mode]))


def _ca_state_ready(page):
    """证书模式的前置：根证书必须已装进信任库。"""
    try:
        made, trusted, _thumb = net_accel.ca_state()
    except Exception as exc:  # noqa: BLE001
        messagebox.showerror("证书模式", "读取根证书状态失败：%s" % exc, parent=page.container)
        return False
    if made and trusted:
        return True
    answer = messagebox.askyesno(
        "证书模式需要根证书",
        "这台电脑还没有把本工具的根证书装进系统信任库。\n"
        "不装的话浏览器会提示证书无效，网页打不开。\n\n"
        "现在就生成并安装吗？（Windows 会弹一次安全警告，需点「是」）",
        parent=page.container,
    )
    if not answer:
        return False
    ok, error = net_accel.install_ca()
    _refresh_all_ca_labels(page)
    if not ok:
        messagebox.showerror("安装失败", error or "未知错误", parent=page.container)
        return False
    return True


def offer_takeover(page, error_text):
    """443 被 FastGithub 占着时：问一句，确认后关掉它由本工具接管。

    page 可以为 None（从卡片开关触发、详情页还没打开时）：
    此时没有页面可挂提示，对话框用默认父窗口，接管成功只走状态栏/静默。
    """
    if not error_text or "FastGithub" not in error_text:
        return False
    parent = getattr(page, "container", None) if page is not None else None
    answer = messagebox.askyesno(
        "FastGithub 正在占用 443",
        "%s\n\n"
        "FastGithub 与本组件都要监听 127.0.0.1:443，不能同时工作。\n"
        "现在结束 FastGithub 的进程，由本工具接管吗？" % error_text,
        parent=parent,
    )
    if not answer:
        return False
    ok, text = net_accel.take_over_fastgithub()
    if not ok:
        messagebox.showwarning("接管失败", text, parent=parent)
        return False
    if page is not None:
        page.set_status(text)
    return True


def save_refresh(page, entry_var):
    try:
        minutes = max(1, int(str(entry_var.get()).strip() or 10))
    except (TypeError, ValueError):
        minutes = 10
    if not page.update_section({"refreshMinutes": minutes}):
        messagebox.showerror("保存失败", "无法写入配置文件", parent=page.container)
        return
    manager = page.manager()
    if manager is not None:
        try:
            manager.apply(page.section_config())
        except Exception:  # noqa: BLE001
            pass
    refresh_status(page)
    page.set_status("%s 自动刷新间隔已设为 %d 分钟" % (page.name, minutes))
