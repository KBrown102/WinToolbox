# -*- coding: utf-8 -*-
"""内存清理页。"""

import os
import tkinter as tk
from tkinter import ttk, messagebox

from gui.base import BaseTab
from gui.widgets import attach_tree_menu, copy_text
from modules import common, icon_extract, memory_cleaner


class MemoryTab(BaseTab):
    def __init__(self, master, app=None):
        super().__init__(master, app)
        self._build()
        self.refresh()

    # ------------------------------------------------------------ 界面
    def _build(self):
        info = ttk.LabelFrame(self, text="内存状态", padding=12)
        info.pack(fill="x")

        self.var_total = tk.StringVar(value="-")
        self.var_used = tk.StringVar(value="-")
        self.var_avail = tk.StringVar(value="-")
        self.var_percent = tk.StringVar(value="-")
        self.var_standby = tk.StringVar(value="-")
        self.var_free = tk.StringVar(value="-")
        self.var_commit = tk.StringVar(value="-")

        fields = [
            ("物理内存总量", self.var_total),
            ("已用内存", self.var_used),
            ("可用内存", self.var_avail),
            ("内存使用率", self.var_percent),
            ("已缓存待机（可回收）", self.var_standby),
            ("空闲内存", self.var_free),
            ("提交内存（含页面文件）", self.var_commit),
        ]
        for index, (label, var) in enumerate(fields):
            column = 0 if index < 4 else 2
            row = index if index < 4 else index - 4
            ttk.Label(info, text=label + "：").grid(
                row=row, column=column, sticky="e", padx=(0 if column == 0 else 28, 8), pady=3
            )
            ttk.Label(info, textvariable=var, width=22).grid(row=row, column=column + 1, sticky="w", pady=4)

        gauge = ttk.Frame(info)
        gauge.grid(row=0, column=4, rowspan=4, padx=(28, 0), sticky="nw")
        ttk.Label(gauge, text="使用率").pack(anchor="w")
        self.bar = ttk.Progressbar(gauge, length=240, maximum=100, mode="determinate")
        self.bar.pack(pady=6)
        ttk.Label(gauge, text="可用 = 已缓存待机 + 空闲", foreground="#6b7280").pack(anchor="w")

        actions = ttk.LabelFrame(self, text="清理操作", padding=12)
        actions.pack(fill="x", pady=(10, 0))

        buttons = ttk.Frame(actions)
        buttons.pack(anchor="w")

        self.btn_refresh = ttk.Button(buttons, text="刷新状态", command=self.refresh)
        self.btn_refresh.pack(side="left")

        self.btn_clean = ttk.Button(buttons, text="一键内存清理", command=self.clean_memory)
        self.btn_clean.pack(side="left", padx=8)

        self.btn_standby = ttk.Button(buttons, text="清空待机列表（深度）", command=self.purge_standby)
        self.btn_standby.pack(side="left")

        self.btn_cache = ttk.Button(buttons, text="仅释放系统文件缓存", command=self.flush_cache)
        self.btn_cache.pack(side="left", padx=8)

        ttk.Label(
            actions,
            text="一键清理只摘除进程工作集：腾出来的页面会变成待机缓存或待写回的已修改页，可用内存多半不变。"
                 "要让「已缓存待机」归零得用清空待机列表，代价是文件缓存失效、常用程序下次打开重新读盘。",
            wraplength=980,
            justify="left",
        ).pack(anchor="w", pady=(10, 0))

        bottom = ttk.Frame(self)
        bottom.pack(fill="both", expand=True, pady=(10, 0))
        bottom.columnconfigure(0, weight=1, minsize=360)
        bottom.columnconfigure(1, weight=2, minsize=520)
        bottom.rowconfigure(0, weight=1)

        log_wrap = ttk.LabelFrame(bottom, text="运行日志", padding=8)
        log_wrap.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        log_frame, self.log_box = self.make_log(log_wrap, height=3)
        log_frame.pack(fill="both", expand=True)

        top_frame = ttk.LabelFrame(bottom, text="内存占用前 8 的进程", padding=8)
        top_frame.grid(row=0, column=1, sticky="nsew")
        container, self.top_tree = self.make_tree(
            top_frame, ("进程名", "PID", "内存占用"), widths=(200, 64, 110), height=8, with_icon=True
        )
        container.pack(fill="both", expand=True)

    # ------------------------------------------------------------ 数据
    def refresh(self):
        def job(_progress):
            info = memory_cleaner.get_memory_info()
            details = memory_cleaner.get_memory_details()
            tops = memory_cleaner.get_top_processes(8)
            for row in tops:
                row["exe"] = icon_extract.exe_from_pid(row["pid"])
                row["icon"] = icon_extract.extract_exe_icon(row["exe"], 16) if row["exe"] else None
            return info, details, tops

        def done(payload):
            info, details, tops = payload
            self.var_total.set(common.format_bytes(info["total"]))
            self.var_used.set(common.format_bytes(info["used"]))
            self.var_avail.set(common.format_bytes(info["available"]))
            self.var_percent.set(common.format_percent(info["percent"]))
            if details.get("ok"):
                self.var_standby.set(common.format_bytes(details["standby"]))
                self.var_free.set(common.format_bytes(details["free_zero"]))
            else:
                self.var_standby.set("读取失败（无权限或计数器不可用）")
                self.var_free.set("-")
            self.var_commit.set(
                "%s / %s" % (common.format_bytes(info["page_total"] - info["page_available"]),
                             common.format_bytes(info["page_total"]))
            )
            self.bar["value"] = info["percent"]

            self.top_tree.delete(*self.top_tree.get_children())
            self._tops = {}
            for row in tops:
                pid = str(row["pid"])
                self._tops[pid] = row
                self.top_tree.insert(
                    "",
                    "end",
                    iid=pid,
                    image=self.icons.from_pil(("mem", pid), row.get("icon")),
                    values=(row["name"], row["pid"], common.format_bytes(row["memory"])),
                )
            self.app.set_status("内存状态已刷新")

        self.run_async(job, done)

    def on_show(self):
        self.refresh()

    # ------------------------------------------------------------ 右键菜单
    def _current_row(self):
        selection = self.top_tree.selection()
        if not selection:
            return None
        return getattr(self, "_tops", {}).get(selection[0])

    def _menu_items(self):
        row = self._current_row()
        if row is None:
            return []
        exe = row.get("exe") or ""
        exists = bool(exe) and os.path.isfile(exe)
        return [
            ("打开文件所在位置", (lambda: self._reveal(exe)) if exists else None),
            ("启动该程序", (lambda: self._launch(exe)) if exists else None),
            None,
            ("复制进程名称", lambda: copy_text(self, row.get("name") or "")),
            ("复制进程路径", lambda: copy_text(self, exe)),
            ("复制 PID", lambda: copy_text(self, str(row.get("pid") or ""))),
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

    # ------------------------------------------------------------ 清理
    def _busy_buttons(self):
        return [self.btn_clean, self.btn_refresh, self.btn_cache, self.btn_standby]

    def clean_memory(self):
        if not messagebox.askyesno(
            "确认",
            "将清空所有可访问进程的工作集。\n"
            "页面不会丢失，进程也不会被结束，但腾出来的页面大多会变成待机缓存或待写回的已修改页，"
            "可用内存往往变化不大。是否继续？",
            parent=self,
        ):
            return
        self.set_busy(True, self._busy_buttons())
        self.clear_log(self.log_box)
        self.log_line("开始清理进程工作集 ...")

        def job(progress):
            return memory_cleaner.empty_working_sets(
                progress_cb=lambda done, total: progress({"done": done, "total": total})
            )

        def on_progress(payload):
            self.app.set_status("正在清理进程工作集 %d / %d" % (payload["done"], payload["total"]))

        def done(result):
            self.log_line("进程工作集：成功 %d 个 / 跳过或失败 %d 个" % (result["success"], result["failed"]))
            self.log_line("工作集摘除：%s（这部分从进程账上移走）"
                          % common.format_bytes(result.get("trimmed", 0)))
            self.log_line("可用内存变化：%s（摘除的页面多数转成待机缓存/已修改页，可用不会等额上涨）"
                          % common.format_bytes(result["freed"]))
            flushed = memory_cleaner.flush_system_cache()
            self.log_line("系统文件缓存释放：%s" % ("成功" if flushed else "未生效（需要管理员权限）"))
            self.set_busy(False, self._busy_buttons())
            self.refresh()

        def failed(exc):
            self.set_busy(False, self._busy_buttons())
            self.log_line("清理失败：%s" % exc)

        self.run_async(job, done, failed, on_progress)

    def purge_standby(self):
        if not messagebox.askyesno(
            "清空待机列表",
            "会把当前所有可回收的缓存页丢掉：文件缓存随之失效，常用程序下次打开要重新读盘。\n"
            "可用内存不会因此变多（本来就已经算在里面），只是「已缓存」变成「空闲」。\n"
            "这一项就是电脑管家里「内存临时垃圾」对应的动作。是否继续？",
            parent=self,
        ):
            return
        before = memory_cleaner.get_memory_details()
        self.set_busy(True, self._busy_buttons())
        self.log_line("清空待机列表 ...")
        if before.get("ok"):
            self.log_line("清理前：待机 %s / 空闲 %s"
                          % (common.format_bytes(before["standby"]),
                             common.format_bytes(before["free_zero"])))

        def job(_progress):
            return memory_cleaner.purge_standby()

        def done(result):
            after = memory_cleaner.get_memory_details()
            if result.get("ok"):
                self.log_line("清空待机列表：成功")
            else:
                self.log_line("清空待机列表：失败 %s" % result.get("error", ""))
            if before.get("ok") and after.get("ok"):
                self.log_line("清理后：待机 %s / 空闲 %s"
                              % (common.format_bytes(after["standby"]),
                                 common.format_bytes(after["free_zero"])))
                self.log_line("待机减少 %s，空闲增加 %s"
                              % (common.format_bytes(max(0, before["standby"] - after["standby"])),
                                 common.format_bytes(max(0, after["free_zero"] - before["free_zero"]))))
            self.set_busy(False, self._busy_buttons())
            self.app.set_status("待机列表已清空" if result.get("ok") else "清空待机列表失败")
            self.refresh()

        def failed(exc):
            self.set_busy(False, self._busy_buttons())
            self.log_line("清空待机列表异常：%s" % exc)

        self.run_async(job, done, failed)

    def flush_cache(self):
        self.log_line("尝试释放系统文件缓存 ...")
        ok = memory_cleaner.flush_system_cache()
        self.log_line("结果：%s" % ("成功" if ok else "未生效，请以管理员身份运行后重试"))
        self.refresh()

    def log_line(self, message: str):
        self.log(self.log_box, message)
