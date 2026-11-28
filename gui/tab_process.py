# -*- coding: utf-8 -*-
"""进程管理页。"""

import os
import time
import tkinter as tk
from tkinter import ttk, messagebox

from gui.base import BaseTab
from gui.row_pool import RowPool
from gui.widgets import attach_tree_menu, copy_text
from modules import common, icon_extract, process_manager


class ProcessTab(BaseTab):
    # 列表数据有效期：这段时间内切回本页直接沿用上次结果，不再枚举一遍进程
    REFRESH_TTL = 10.0
    # 筛选框输入的合并延迟（毫秒），避免每敲一个字就重排一遍
    FILTER_DELAY = 120

    def __init__(self, master, app=None):
        super().__init__(master, app)
        self.all_rows = []
        self._rows_by_pid = {}
        self._loaded_at = 0.0
        self._filter_job = None
        self._refreshing = False
        self._build()
        self.row_pool = RowPool(self.tree)

    # ------------------------------------------------------------ 界面
    def _build(self):
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x")

        self.btn_refresh = ttk.Button(toolbar, text="刷新进程列表", command=self.refresh)
        self.btn_refresh.pack(side="left")

        ttk.Label(toolbar, text="筛选：").pack(side="left", padx=(12, 2))
        self.var_filter = tk.StringVar()
        self.var_filter.trace_add("write", lambda *_: self._schedule_filter())
        entry = ttk.Entry(toolbar, textvariable=self.var_filter, width=26)
        entry.pack(side="left")

        ttk.Label(toolbar, text="排序：").pack(side="left", padx=(12, 2))
        self.var_sort = tk.StringVar(value="内存占用")
        combo = ttk.Combobox(
            toolbar,
            textvariable=self.var_sort,
            values=("内存占用", "CPU 占用", "进程名", "PID"),
            width=10,
            state="readonly",
        )
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>", lambda _e: self.apply_filter())

        self.btn_detail = ttk.Button(toolbar, text="查看详情", command=self.show_detail)
        self.btn_detail.pack(side="right")

        self.btn_kill = ttk.Button(toolbar, text="结束进程", command=lambda: self.kill(False))
        self.btn_kill.pack(side="right", padx=6)

        self.btn_kill_force = ttk.Button(toolbar, text="强制结束", command=lambda: self.kill(True))
        self.btn_kill_force.pack(side="right")

        columns = ("PID", "进程名", "CPU", "内存", "内存占比", "状态", "用户", "路径")
        container, self.tree = self.make_tree(
            self, columns, widths=(80, 220, 80, 110, 90, 90, 200, 420), height=18,
            with_icon=True,
        )
        container.pack(fill="both", expand=True, pady=(10, 0))
        self.tree.bind("<Double-1>", lambda _e: self.show_detail())
        attach_tree_menu(self.tree, self._menu_items)

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", pady=(8, 0))
        self.summary = tk.StringVar(value="")
        ttk.Label(bottom, textvariable=self.summary).pack(side="left")
        self.log_front, self.log_box = self.make_log(self, height=5)
        self.log_front.pack(fill="both", expand=False, pady=(6, 0))

    def _schedule_filter(self):
        """筛选框每敲一个字只登记一次延迟任务，停下后再重排。"""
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
        self.set_busy(True, [self.btn_refresh, self.btn_kill, self.btn_kill_force])
        self.app.set_status("正在读取进程列表 ...")

        def job(progress):
            # 第一段：先把进程行枚举出来（不含 CPU），界面立刻有东西看
            rows = process_manager.list_processes(with_cpu=False)
            for row in rows:
                exe = (row.get("exe") or "").strip()
                row["icon"] = icon_extract.extract_exe_icon(exe, 16) if exe else None
            progress(("rows", rows))
            # 第二段：采一段 CPU，再把数字填进同一批行里
            process_manager.sample_cpu(rows)
            progress(("cpu", rows))
            return rows

        def on_progress(payload):
            stage, rows = payload
            self.all_rows = rows
            self.apply_filter()
            if stage == "rows":
                self.app.set_status("进程列表已就绪，正在采样 CPU ...")

        def done(rows):
            self._refreshing = False
            self.all_rows = rows
            self._loaded_at = time.time()
            self.apply_filter()
            self.set_busy(False, [self.btn_refresh, self.btn_kill, self.btn_kill_force])
            self.app.set_status("进程列表已刷新")
            self.log_line("读取到 %d 个进程" % len(rows))

        def failed(exc):
            self._refreshing = False
            self.set_busy(False, [self.btn_refresh, self.btn_kill, self.btn_kill_force])
            self.log_line("读取进程失败：%s" % exc)

        self.run_async(job, done, failed, on_progress)

    def on_show(self):
        """切到本页时按需刷新：数据还新就直接沿用，别每次都重新枚举 300+ 进程。"""
        if self._refreshing:
            return
        if not self.all_rows or (time.time() - self._loaded_at) > self.REFRESH_TTL:
            self.refresh()

    # ------------------------------------------------------------ 落表
    def apply_filter(self):
        keyword = (self.var_filter.get() or "").strip().lower()
        rows = self.all_rows
        if keyword:
            rows = [
                row for row in rows
                if keyword in row["name"].lower()
                or keyword == str(row["pid"])
                or keyword in (row["exe"] or "").lower()
            ]

        sort_key = self.var_sort.get()
        if sort_key == "CPU 占用":
            rows = sorted(rows, key=lambda r: r["cpu"], reverse=True)
        elif sort_key == "进程名":
            rows = sorted(rows, key=lambda r: r["name"].lower())
        elif sort_key == "PID":
            rows = sorted(rows, key=lambda r: r["pid"])
        else:
            rows = sorted(rows, key=lambda r: r["memory"], reverse=True)

        self._render_rows(rows)

    def _render_rows(self, rows):
        """把目标行清单同步进表格：已有行只改变化的部分，缺的补，多的退进对象池。"""
        self._rows_by_pid = {}
        desired = []
        total_memory = 0
        for row in rows:
            total_memory += row["memory"]
            pid = str(row["pid"])
            self._rows_by_pid[pid] = row
            desired.append(
                (
                    pid,
                    (
                        row["pid"],
                        row["name"],
                        "%.1f%%" % row["cpu"],
                        common.format_bytes(row["memory"]),
                        "",
                        row["status"],
                        row["user"],
                        row["exe"],
                    ),
                    ("dim",) if row["protected"] else (),
                    self.icons.from_pil(self._icon_key(row), row.get("icon")),
                )
            )
        self.row_pool.sync(desired)
        self.summary.set(
            "共 %d 个进程，合计占用内存 %s（灰显为系统关键进程，不可结束）"
            % (len(rows), common.format_bytes(total_memory))
        )

    @staticmethod
    def _icon_key(row):
        """图标按 exe 路径复用，同一程序的多个进程共用一张 PhotoImage。"""
        exe = (row.get("exe") or "").strip()
        if exe:
            return ("proc", os.path.normcase(exe))
        return ("proc", "none")

    # ------------------------------------------------------------ 右键菜单
    def _current_row(self):
        selection = self.tree.selection()
        if not selection:
            return None
        return self._rows_by_pid.get(selection[0])

    def _row_exe(self):
        row = self._current_row() or {}
        exe = row.get("exe") or ""
        return exe if exe and os.path.isfile(exe) else ""

    def _menu_items(self):
        if self._current_row() is None:
            return []
        exe = self._row_exe()
        return [
            ("查看进程详情", self.show_detail),
            ("打开文件所在位置", (lambda: self._reveal(exe)) if exe else None),
            ("启动该程序", (lambda: self._launch(exe)) if exe else None),
            None,
            ("复制进程路径", lambda: self._copy_field("exe")),
            ("复制进程名", lambda: self._copy_field("name")),
            ("复制 PID", lambda: self._copy_field("pid")),
            None,
            ("结束进程", lambda: self.kill(False)),
            ("强制结束进程", lambda: self.kill(True)),
        ]

    def _reveal(self, exe):
        try:
            folder = common.open_containing_folder(exe)
        except Exception as exc:  # noqa: BLE001
            messagebox.showwarning("无法打开", str(exc), parent=self)
            return
        self.log_line("已打开目录：%s" % folder)
        self.app.set_status("已定位到：%s" % folder)

    def _launch(self, exe):
        try:
            common.open_path(exe)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("启动失败", str(exc), parent=self)
            return
        self.log_line("已启动程序：%s" % exe)

    def _copy_field(self, field):
        row = self._current_row()
        if row is None:
            messagebox.showinfo("提示", "请先选择一个进程。", parent=self)
            return
        copy_text(self, str(row.get(field) or ""))

    def _selected_pid(self):
        selection = self.tree.selection()
        if not selection:
            return None
        try:
            return int(selection[0])
        except ValueError:
            return None

    # ------------------------------------------------------------ 操作
    def show_detail(self):
        pid = self._selected_pid()
        if pid is None:
            messagebox.showinfo("提示", "请先选择一个进程。", parent=self)
            return

        try:
            detail = process_manager.get_process_detail(pid)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("读取失败", str(exc), parent=self)
            return

        created = ""
        if detail.get("create_time"):
            created = time.strftime(
                "%Y-%m-%d %H:%M:%S", time.localtime(detail["create_time"])
            )

        lines = [
            "进程名：%s" % detail.get("name", ""),
            "PID：%s" % detail.get("pid", ""),
            "父进程：%s" % detail.get("parent", ""),
            "状态：%s" % detail.get("status", ""),
            "用户：%s" % detail.get("user", ""),
            "内存占用：%s（%.2f%%）" % (common.format_bytes(detail.get("memory", 0)),
                                       detail.get("memory_percent", 0.0)),
            "CPU 占用：%.1f%%" % detail.get("cpu_percent", 0.0),
            "线程数：%s" % detail.get("threads", ""),
            "句柄数：%s" % detail.get("handles", ""),
            "网络连接数：%s" % detail.get("connections", ""),
            "启动时间：%s" % created,
            "可执行文件：%s" % detail.get("exe", ""),
            "工作目录：%s" % detail.get("cwd", ""),
            "命令行：%s" % detail.get("cmdline", ""),
        ]
        messagebox.showinfo("进程详情（PID %d）" % pid, "\n".join(lines), parent=self)

    def kill(self, force: bool):
        pid = self._selected_pid()
        if pid is None:
            messagebox.showinfo("提示", "请先选择一个进程。", parent=self)
            return

        name = self.tree.item(str(pid), "values")[1]
        action = "强制结束" if force else "结束"
        if force:
            prompt = (
                "即将强制结束进程：\n\n%s（PID %d）\n\n"
                "强制结束不会给程序保存数据的机会，可能造成数据丢失或程序异常。\n是否继续？"
                % (name, pid)
            )
        else:
            prompt = "即将结束进程：\n\n%s（PID %d）\n\n是否继续？" % (name, pid)

        if not messagebox.askyesno("确认%s" % action, prompt, parent=self):
            return

        try:
            result = process_manager.kill_process(pid, force=force)
        except Exception as exc:  # noqa: BLE001
            self.log_line("结束进程失败：%s" % exc)
            messagebox.showerror("结束失败", str(exc), parent=self)
            return

        if result["ok"]:
            self.log_line("已结束进程 %s（PID %d，方式：%s）" % (result["name"], pid, result["method"]))
        else:
            self.log_line("未能结束 %s（PID %d）：%s" % (result["name"], pid, result["reason"]))
        self.refresh()

    def log_line(self, message: str):
        self.log(self.log_box, message)
