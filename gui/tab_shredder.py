# -*- coding: utf-8 -*-
"""文件解锁与安全粉碎页。"""

import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from gui.base import BaseTab
from gui import theme
from gui.theme import C
from gui.widgets import attach_listbox_menu, copy_text
from modules import common, file_shredder

try:
    from tkinterdnd2 import DND_FILES
except Exception:  # noqa: BLE001
    DND_FILES = None


class ShredderTab(BaseTab):
    def __init__(self, master, app=None):
        super().__init__(master, app)
        self.paths = []
        self._build()

    # ------------------------------------------------------------ 界面
    def _build(self):
        picker = ttk.LabelFrame(self, text="目标文件 / 文件夹", padding=10)
        picker.pack(fill="both", expand=False)

        row = ttk.Frame(picker)
        row.pack(fill="x")
        ttk.Button(row, text="添加文件", command=self.add_files).pack(side="left")
        ttk.Button(row, text="添加文件夹", command=self.add_folder).pack(side="left", padx=6)
        ttk.Button(row, text="移除选中", command=self.remove_selected).pack(side="left")
        ttk.Button(row, text="清空列表", command=self.clear_list).pack(side="left", padx=6)
        ttk.Label(
            row,
            text="  可直接把文件 / 文件夹拖进本页添加到列表",
            foreground=C.TEXT_DIM,
        ).pack(side="left", padx=12)

        list_frame = ttk.Frame(picker)
        list_frame.pack(fill="both", expand=True, pady=(8, 0))
        self.listbox = tk.Listbox(list_frame, height=8, selectmode="extended")
        vbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.listbox.yview)
        hbar = ttk.Scrollbar(list_frame, orient="horizontal", command=self.listbox.xview)
        self.listbox.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        theme.style_listbox(self.listbox)
        attach_listbox_menu(self.listbox, self._menu_items)
        self.listbox.grid(row=0, column=0, sticky="nsew")
        vbar.grid(row=0, column=1, sticky="ns")
        hbar.grid(row=1, column=0, sticky="ew")
        list_frame.rowconfigure(0, weight=1)
        list_frame.columnconfigure(0, weight=1)

        self._enable_drop_target()

        unlock = ttk.LabelFrame(self, text="占用检查与解锁", padding=10)
        unlock.pack(fill="x", pady=(10, 0))
        self.btn_check = ttk.Button(unlock, text="检查占用情况", command=self.check_locks)
        self.btn_check.pack(side="left")
        self.btn_unlock = ttk.Button(unlock, text="解除占用", command=self.unlock)
        self.btn_unlock.pack(side="left", padx=6)
        ttk.Label(
            unlock,
            text="解除占用会请求关闭正在使用该文件的程序（可选择是否强制关闭），请先保存相关程序中的数据。",
        ).pack(side="left", padx=12)

        shred = ttk.LabelFrame(self, text="安全粉碎", padding=10)
        shred.pack(fill="x", pady=(10, 0))
        row = ttk.Frame(shred)
        row.pack(fill="x")
        ttk.Label(row, text="覆写轮数：").pack(side="left")
        self.var_passes = tk.IntVar(value=3)
        ttk.Spinbox(row, from_=1, to=7, textvariable=self.var_passes, width=5).pack(side="left")
        ttk.Label(row, text="（1-7 轮，轮数越多越难恢复，也越慢）").pack(side="left", padx=(6, 12))
        self.btn_shred = ttk.Button(row, text="开始粉碎", command=self.shred)
        self.btn_shred.pack(side="left")
        ttk.Label(
            shred,
            text="粉碎不可恢复：将用随机数据覆写文件全部扇区后删除，请务必确认目标文件不再需要。",
            foreground=C.DANGER,
            wraplength=520,
            justify="left",
        ).pack(anchor="w", pady=(6, 0))

        log_frame, self.log_box = self.make_log(self, height=8)
        log_frame.pack(fill="both", expand=True, pady=(10, 0))

    # ------------------------------------------------------------ 拖拽支持
    def _enable_drop_target(self):
        """把整页注册为文件拖放目标（tkinterdnd2，未安装时静默跳过）。"""
        if DND_FILES is None:
            return
        try:
            self.drop_target_register(DND_FILES)
            self.dnd_bind("<<Drop>>", self._on_drop)
            self.dnd_bind("<<DragEnter>>", self._on_drag_enter)
            self.dnd_bind("<<DragLeave>>", self._on_drag_leave)
        except Exception:  # noqa: BLE001
            pass

    def _on_drag_enter(self, _event):
        try:
            self.listbox.configure(highlightthickness=2, highlightbackground=C.ACCENT)
        except tk.TclError:
            pass
        if self.app is not None:
            self.app.set_status("松开鼠标即可把文件 / 文件夹添加到粉碎列表")

    def _on_drag_leave(self, _event):
        try:
            self.listbox.configure(highlightthickness=0)
        except tk.TclError:
            pass

    def _on_drop(self, event):
        try:
            self.listbox.configure(highlightthickness=0)
        except tk.TclError:
            pass
        try:
            paths = self.tk.splitlist(event.data)
        except Exception:  # noqa: BLE001
            paths = [event.data]
        count = self._add(paths)
        if self.app is not None:
            if count:
                self.app.set_status("已通过拖拽添加 %d 个目标" % count)
            else:
                self.app.set_status("拖入的目标已全部在列表中，未新增")

    # ------------------------------------------------------------ 列表管理
    def _add(self, paths):
        added = 0
        for path in paths:
            if not path:
                continue
            full = os.path.abspath(path)
            if full in self.paths:
                continue
            self.paths.append(full)
            self.listbox.insert("end", full)
            added += 1
        if added:
            self.log_line("已添加 %d 个目标" % added)
        return added

    def add_files(self):
        files = filedialog.askopenfilenames(parent=self, title="选择要处理或粉碎的文件")
        self._add(files)

    def add_folder(self):
        folder = filedialog.askdirectory(parent=self, title="选择要处理或粉碎的文件夹")
        self._add([folder])

    def remove_selected(self):
        selected = list(self.listbox.curselection())
        for index in reversed(selected):
            self.listbox.delete(index)
            del self.paths[index]
        self.log_line("已移除 %d 个目标" % len(selected))

    def clear_list(self):
        self.listbox.delete(0, "end")
        self.paths = []

    # ------------------------------------------------------------ 右键菜单
    def _current_path(self):
        selected = list(self.listbox.curselection())
        if not selected:
            return ""
        index = selected[0]
        return self.paths[index] if 0 <= index < len(self.paths) else ""

    def _menu_items(self):
        path = self._current_path()
        if not path:
            return []
        exists = os.path.exists(path)
        return [
            ("打开所在目录", self._open_location if exists else None),
            ("打开该项目", self._open_self if exists else None),
            None,
            ("复制路径", self._copy_path),
            ("从列表移除", self.remove_selected),
        ]

    def _open_location(self):
        path = self._current_path()
        if not path:
            return
        try:
            if os.path.isdir(path):
                common.open_path(path)
                folder = path
            else:
                folder = common.open_containing_folder(path)
        except Exception as exc:  # noqa: BLE001
            messagebox.showwarning("无法打开", str(exc), parent=self)
            return
        self.log_line("已打开目录：%s" % folder)
        self.app.set_status("已打开目录：%s" % folder)

    def _open_self(self):
        try:
            common.open_path(self._current_path())
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("无法打开", str(exc), parent=self)

    def _copy_path(self):
        copy_text(self, self._current_path())

    # ------------------------------------------------------------ 占用检查
    def check_locks(self):
        if not self.paths:
            messagebox.showinfo("提示", "请先添加文件或文件夹。", parent=self)
            return
        if file_shredder.rstrtmgr is None:
            messagebox.showerror("不可用", "当前系统不支持重启管理器，无法检查占用。", parent=self)
            return

        paths = list(self.paths)
        self.set_busy(True, [self.btn_check, self.btn_unlock, self.btn_shred])
        self.app.set_status("正在检查文件占用 ...")

        def job(_progress):
            report = []
            for path in paths:
                entry = {"path": path, "lockers": [], "error": "", "access": None}
                try:
                    entry["access"] = file_shredder.check_file_access(path)
                    entry["lockers"] = file_shredder.get_file_lockers([path])
                except Exception as exc:  # noqa: BLE001
                    entry["error"] = str(exc)
                report.append(entry)
            return report

        def done(report):
            self.set_busy(False, [self.btn_check, self.btn_unlock, self.btn_shred])
            self.app.set_status("占用检查完成")
            locker_count = 0
            for entry in report:
                self.log_line("目标：%s" % entry["path"])
                if entry["error"]:
                    self.log_line("    检查失败：%s" % entry["error"])
                    continue
                access = entry.get("access") or {}
                self.log_line(
                    "    可读：%s  可写：%s  只读保护：%s"
                    % ("是" if access.get("readable") else "否",
                       "是" if access.get("writable") else "否",
                       "是" if access.get("protected") else "否")
                )
                if entry["lockers"]:
                    locker_count += len(entry["lockers"])
                    for locker in entry["lockers"]:
                        self.log_line("    被占用：%s（PID %d）" % (locker["name"], locker["pid"]))
                else:
                    self.log_line("    未被其它进程占用")
            if locker_count == 0:
                messagebox.showinfo("检查完成", "未发现占用这些目标的进程。", parent=self)

        def failed(exc):
            self.set_busy(False, [self.btn_check, self.btn_unlock, self.btn_shred])
            self.log_line("检查失败：%s" % exc)

        self.run_async(job, done, failed)

    def unlock(self):
        if not self.paths:
            messagebox.showinfo("提示", "请先添加文件或文件夹。", parent=self)
            return

        force = messagebox.askyesno(
            "解除占用方式",
            "是否强制关闭占用这些文件的程序？\n\n"
            "是：强制关闭（可能丢失被关闭程序中未保存的数据）\n"
            "否：仅正常请求关闭（程序可能弹出保存提示）",
            parent=self,
        )

        paths = list(self.paths)
        self.set_busy(True, [self.btn_check, self.btn_unlock, self.btn_shred])
        self.app.set_status("正在解除占用 ...")

        def job(_progress):
            return file_shredder.unlock_file(paths, force=force)

        def done(result):
            self.set_busy(False, [self.btn_check, self.btn_unlock, self.btn_shred])
            if result["ok"]:
                if result["closed"]:
                    for locker in result["closed"]:
                        self.log_line("已请求关闭：%s（PID %d）" % (locker["name"], locker["pid"]))
                else:
                    self.log_line("未发现占用，无需解除")
                messagebox.showinfo("完成", result["reason"] or "已发送关闭请求。", parent=self)
            else:
                self.log_line("解除占用失败：%s" % result["reason"])
                messagebox.showerror("失败", result["reason"], parent=self)
            self.app.set_status("解除占用操作结束")

        def failed(exc):
            self.set_busy(False, [self.btn_check, self.btn_unlock, self.btn_shred])
            self.log_line("解除占用失败：%s" % exc)

        self.run_async(job, done, failed)

    # ------------------------------------------------------------ 粉碎
    def shred(self):
        if not self.paths:
            messagebox.showinfo("提示", "请先添加文件或文件夹。", parent=self)
            return

        file_count = 0
        total_size = 0
        for path in self.paths:
            if os.path.isfile(path):
                file_count += 1
                try:
                    total_size += os.path.getsize(path)
                except OSError:
                    pass
            elif os.path.isdir(path):
                for root, _dirs, files in os.walk(path):
                    for name in files:
                        file_count += 1
                        try:
                            total_size += os.path.getsize(os.path.join(root, name))
                        except OSError:
                            pass

        passes = max(1, min(int(self.var_passes.get()), 7))
        first = messagebox.askyesno(
            "确认粉碎（不可恢复）",
            "即将对以下目标执行安全粉碎：\n\n"
            "目标数量：%d\n文件数量：%d\n合计大小：%s\n覆写轮数：%d\n\n"
            "粉碎后的数据无法通过常规手段恢复，且不会进入回收站。\n是否继续？"
            % (len(self.paths), file_count, common.format_bytes(total_size), passes),
            parent=self,
        )
        if not first:
            return

        second = messagebox.askyesno(
            "再次确认",
            "请再次确认：真的要永久销毁这 %d 个文件吗？" % file_count,
            parent=self,
        )
        if not second:
            return

        paths = list(self.paths)
        self.set_busy(True, [self.btn_check, self.btn_unlock, self.btn_shred])
        self.app.set_status("正在粉碎文件 ...")

        def job(progress):
            return file_shredder.shred_paths(paths, passes=passes, progress_cb=progress)

        def on_progress(payload):
            phase = payload.get("phase")
            if phase == "batch":
                self.app.set_status(
                    "粉碎进度 %d / %d" % (payload["index"], payload["total"])
                )

        def done(result):
            self.set_busy(False, [self.btn_check, self.btn_unlock, self.btn_shred])
            self.log_line(
                "粉碎完成：成功 %d 个，失败 %d 个，销毁数据 %s"
                % (result["success"], result["failed"], common.format_bytes(result["freed"]))
            )
            for error in result["errors"]:
                self.log_line("    失败：%s" % error)
            if result["skipped_dirs"]:
                for path in result["skipped_dirs"]:
                    self.log_line("    目录未删除（可能仍有占用或被保留）：%s" % path)
            self.app.set_status("文件粉碎完成")
            self.clear_list()
            messagebox.showinfo(
                "完成",
                "粉碎结束：成功 %d 个，失败 %d 个。" % (result["success"], result["failed"]),
                parent=self,
            )

        def failed(exc):
            self.set_busy(False, [self.btn_check, self.btn_unlock, self.btn_shred])
            self.log_line("粉碎失败：%s" % exc)

        self.run_async(job, done, failed, on_progress)

    def log_line(self, message: str):
        self.log(self.log_box, message)
