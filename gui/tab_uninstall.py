# -*- coding: utf-8 -*-
"""应用卸载页。"""

import os
import time
import tkinter as tk
from tkinter import ttk, messagebox

from gui.base import BaseTab
from gui.row_pool import RowPool
from gui.widgets import attach_tree_menu, copy_text
from modules import app_uninstaller, common, icon_extract


class UninstallTab(BaseTab):
    # 程序列表的有效期：这段时间内切回本页直接沿用上次结果，不再读一遍注册表
    REFRESH_TTL = 10.0
    # 搜索框输入的合并延迟（毫秒）
    FILTER_DELAY = 120

    def __init__(self, master, app=None):
        super().__init__(master, app)
        self.all_apps = []
        self._apps_by_iid = {}
        self._loaded_at = 0.0
        self._filter_job = None
        self._refreshing = False
        self._build()
        self.row_pool = RowPool(self.tree)

    # ------------------------------------------------------------ 界面
    def _build(self):
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x")

        self.btn_refresh = ttk.Button(toolbar, text="刷新程序列表", command=self.refresh)
        self.btn_refresh.pack(side="left")

        ttk.Label(toolbar, text="搜索：").pack(side="left", padx=(12, 2))
        self.var_filter = tk.StringVar()
        self.var_filter.trace_add("write", lambda *_: self._schedule_filter())
        ttk.Entry(toolbar, textvariable=self.var_filter, width=30).pack(side="left")

        self.btn_open_dir = ttk.Button(toolbar, text="打开安装目录", command=self.open_location)
        self.btn_open_dir.pack(side="right")

        self.btn_uninstall_quiet = ttk.Button(
            toolbar, text="静默卸载", command=lambda: self.uninstall(True)
        )
        self.btn_uninstall_quiet.pack(side="right", padx=6)

        self.btn_uninstall = ttk.Button(toolbar, text="卸载", command=lambda: self.uninstall(False))
        self.btn_uninstall.pack(side="right")

        columns = ("名称", "版本", "发布者", "安装日期", "估算大小", "卸载命令")
        container, self.tree = self.make_tree(
            self, columns, widths=(300, 110, 220, 100, 100, 420), height=18, with_icon=True
        )
        container.pack(fill="both", expand=True, pady=(10, 0))
        self.tree.bind("<Double-1>", lambda _e: self.uninstall(False))
        attach_tree_menu(self.tree, self._menu_items)

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", pady=(8, 0))
        self.summary = tk.StringVar(value="")
        ttk.Label(bottom, textvariable=self.summary).pack(side="left")

        log_frame, self.log_box = self.make_log(self, height=6)
        log_frame.pack(fill="both", expand=True, pady=(6, 0))

    # ------------------------------------------------------------ 数据
    def _schedule_filter(self):
        if self._filter_job is not None:
            try:
                self.after_cancel(self._filter_job)
            except tk.TclError:
                pass
        self._filter_job = self.after(self.FILTER_DELAY, self._run_filter_job)

    def _run_filter_job(self):
        self._filter_job = None
        self.apply_filter()

    def refresh(self):
        if self._refreshing:
            return
        self._refreshing = True
        self.set_busy(True, [self.btn_refresh, self.btn_uninstall, self.btn_uninstall_quiet])
        self.app.set_status("正在读取已安装程序列表 ...")

        def job(progress):
            # 第一段：先读注册表把程序列出来，界面立刻有内容
            apps = app_uninstaller.list_installed_apps()
            progress(("rows", apps))
            # 第二段：逐个取图标，取到就把图标补进同一批行
            for app in apps:
                try:
                    app["_icon"] = icon_extract.get_icon_for_app(app, 16)
                except Exception:  # noqa: BLE001
                    app["_icon"] = None
            progress(("icons", apps))
            return apps

        def on_progress(payload):
            stage, apps = payload
            self.all_apps = apps
            self.apply_filter()
            if stage == "rows":
                self.app.set_status("程序列表已就绪，正在取程序图标 ...")

        def done(apps):
            self._refreshing = False
            self.all_apps = apps
            self._loaded_at = time.time()
            self.apply_filter()
            self.set_busy(False, [self.btn_refresh, self.btn_uninstall, self.btn_uninstall_quiet])
            self.app.set_status("程序列表已刷新")
            self.log_line("共读取到 %d 个已安装程序" % len(apps))

        def failed(exc):
            self._refreshing = False
            self.set_busy(False, [self.btn_refresh, self.btn_uninstall, self.btn_uninstall_quiet])
            self.log_line("读取失败：%s" % exc)

        self.run_async(job, done, failed, on_progress)

    def on_show(self):
        """切到本页时按需刷新：数据还新就直接沿用，别每次切页都读一遍注册表。"""
        if self._refreshing:
            return
        if not self.all_apps or (time.time() - self._loaded_at) > self.REFRESH_TTL:
            self.refresh()

    def apply_filter(self):
        keyword = (self.var_filter.get() or "").strip().lower()
        apps = [
            app for app in self.all_apps
            if not keyword
            or keyword in app["name"].lower()
            or keyword in (app.get("publisher") or "").lower()
        ]

        self._apps_by_iid = {}
        desired = []
        seen = set()
        for app in apps:
            size_text = "%.1f MB" % (app.get("size_kb", 0) / 1024.0) if app.get("size_kb") else "-"
            iid = self._iid_of(app, seen)
            self._apps_by_iid[iid] = app
            icon_key = (
                "app",
                app.get("name") or "",
                app.get("display_icon") or app.get("install_location") or "",
            )
            desired.append(
                (
                    iid,
                    (
                        app["name"],
                        app.get("version") or "-",
                        app.get("publisher") or "-",
                        app.get("install_date") or "-",
                        size_text,
                        app.get("uninstall_string") or "-",
                    ),
                    (),
                    self.icons.from_pil(icon_key, app.get("_icon")),
                )
            )
        self.row_pool.sync(desired)
        self.summary.set("显示 %d 个程序（共 %d 个）" % (len(apps), len(self.all_apps)))

    @staticmethod
    def _iid_of(app, seen):
        """行的稳定 iid：优先注册表键（唯一且刷新后不变），退回名称+版本组合。"""
        base = (app.get("key_path") or "").strip()
        if not base:
            base = "%s|%s|%s" % (
                app.get("name") or "",
                app.get("version") or "",
                app.get("publisher") or "",
            )
        iid = base
        serial = 2
        while iid in seen:
            iid = "%s#%d" % (base, serial)
            serial += 1
        seen.add(iid)
        return iid

    def _selected_app(self):
        selection = self.tree.selection()
        if not selection:
            return None
        return self._apps_by_iid.get(selection[0])

    # ------------------------------------------------------------ 右键菜单
    def _uninstall_command_for(self, app):
        try:
            return app_uninstaller.build_uninstall_command(app, silent=False)
        except Exception:  # noqa: BLE001
            return app.get("uninstall_string") or ""

    def _menu_items(self):
        app = self._selected_app()
        if app is None:
            return []
        location = (app.get("install_location") or "").strip().strip('"')
        has_location = bool(location) and os.path.isdir(location)
        return [
            ("打开安装目录", self.open_location if has_location else None),
            ("在资源管理器中定位", (lambda: self._reveal(location)) if has_location else None),
            None,
            ("卸载该程序", lambda: self.uninstall(False)),
            ("静默卸载", lambda: self.uninstall(True)),
            None,
            ("复制程序名称", lambda: copy_text(self, app.get("name") or "")),
            ("复制卸载命令", lambda: copy_text(self, self._uninstall_command_for(app))),
            ("复制注册表位置", lambda: copy_text(self, app.get("key_path") or "")),
        ]

    def _reveal(self, location):
        try:
            common.open_containing_folder(location)
        except Exception as exc:  # noqa: BLE001
            messagebox.showwarning("无法打开", str(exc), parent=self)
            return
        self.log_line("已定位到：%s" % location)

    # ------------------------------------------------------------ 操作
    def uninstall(self, silent: bool):
        app = self._selected_app()
        if app is None:
            messagebox.showinfo("提示", "请先选择一个程序。", parent=self)
            return

        command = app_uninstaller.build_uninstall_command(app, silent=silent)
        if not command:
            messagebox.showwarning("无法卸载", "该程序未提供可用的卸载命令。", parent=self)
            return

        mode = "静默卸载" if silent else "卸载"
        prompt = (
            "即将启动该程序的卸载程序：\n\n"
            "程序名称：%s\n版本：%s\n发布者：%s\n\n"
            "将执行的命令：\n%s\n\n"
            "卸载过程由该程序自带的卸载向导完成（可能弹出窗口），是否继续？"
            % (app["name"], app.get("version") or "-", app.get("publisher") or "-", command)
        )
        if not messagebox.askyesno("确认%s" % mode, prompt, parent=self):
            return

        result = app_uninstaller.uninstall_app(app, silent=silent)
        if result["ok"]:
            self.log_line("已启动卸载程序：%s -> %s" % (app["name"], result["command"]))
            self.app.set_status("已调起 %s 的卸载程序，请在弹出的窗口中完成卸载" % app["name"])
        else:
            self.log_line("启动卸载失败：%s（%s）" % (result["reason"], result["command"]))
            messagebox.showerror("启动失败", result["reason"], parent=self)

    def open_location(self):
        app = self._selected_app()
        if app is None:
            messagebox.showinfo("提示", "请先选择一个程序。", parent=self)
            return
        result = app_uninstaller.open_install_location(app)
        if not result["ok"]:
            messagebox.showwarning("无法打开", result["reason"], parent=self)
        else:
            self.log_line("已打开安装目录：%s" % app.get("install_location"))

    def log_line(self, message: str):
        self.log(self.log_box, message)
