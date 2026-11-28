# -*- coding: utf-8 -*-
"""磁盘垃圾清理页。"""

import os
import tkinter as tk
from tkinter import ttk, messagebox

from gui.base import BaseTab
from gui.widgets import attach_tree_menu, copy_text
from modules import common, disk_cleaner


class DiskTab(BaseTab):
    def __init__(self, master, app=None):
        super().__init__(master, app)
        self.targets = []
        self.row_map = {}
        self._build()
        self.load_targets()

    # ------------------------------------------------------------ 界面
    def _build(self):
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x")

        self.btn_refresh = ttk.Button(toolbar, text="重新扫描", command=self.scan_all)
        self.btn_refresh.pack(side="left")

        self.btn_select_all = ttk.Button(toolbar, text="全选", command=lambda: self.toggle_all(True))
        self.btn_select_all.pack(side="left", padx=6)

        self.btn_select_none = ttk.Button(toolbar, text="全不选", command=lambda: self.toggle_all(False))
        self.btn_select_none.pack(side="left")

        self.btn_clean = ttk.Button(toolbar, text="清理选中项", command=self.clean_selected)
        self.btn_clean.pack(side="left", padx=6)

        ttk.Label(
            toolbar,
            text="只清理系统与软件产生的临时文件、缓存和日志，不会删除文档、图片、下载等个人资料。",
        ).pack(side="left", padx=12)

        tree_frame = ttk.LabelFrame(self, text="可清理位置（勾选后执行清理）", padding=8)
        tree_frame.pack(fill="both", expand=True, pady=(10, 0))

        columns = ("选择", "名称", "路径", "文件数", "占用大小", "说明")
        container, self.tree = self.make_tree(
            tree_frame, columns, widths=(60, 170, 380, 80, 100, 320), height=12,
            selectmode="browse",
        )
        container.pack(fill="both", expand=True)
        attach_tree_menu(self.tree, self._menu_items)

        # 用文字符号模拟勾选框，避免额外依赖
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<space>", lambda _e: self._toggle_current())

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", pady=(10, 0))

        self.progress = ttk.Progressbar(bottom, mode="determinate", maximum=100)
        self.progress.pack(fill="x")

        self.summary = tk.StringVar(value="尚未扫描")
        ttk.Label(bottom, textvariable=self.summary).pack(anchor="w", pady=(6, 0))

        log_frame, self.log_box = self.make_log(self, height=8)
        log_frame.pack(fill="both", expand=True, pady=(8, 0))

    # ------------------------------------------------------------ 目标枚举
    def load_targets(self):
        self.targets = disk_cleaner.get_targets()
        self.row_map = {}
        self.tree.delete(*self.tree.get_children())
        for index, target in enumerate(self.targets):
            iid = str(index)
            self.tree.insert(
                "",
                "end",
                iid=iid,
                values=("☐", target["name"], target["path"], "-", "-", target["desc"]),
            )
            self.row_map[iid] = {"target": target, "checked": False, "size": 0, "files": 0}
        self.summary.set("共发现 %d 个可清理位置，点击「重新扫描」开始统计" % len(self.targets))
        self.scan_all()

    # ------------------------------------------------------------ 右键菜单
    def _target(self):
        selection = self.tree.selection()
        if not selection:
            return {}
        return (self.row_map.get(selection[0]) or {}).get("target") or {}

    def _menu_items(self):
        target = self._target()
        path = target.get("path") or ""
        if not path:
            return []
        exists = os.path.isdir(path)
        return [
            ("打开该位置", self._open_target if exists else None),
            None,
            ("复制路径", self._copy_field_path),
            ("复制名称", self._copy_field_name),
        ]

    def _open_target(self):
        path = self._target().get("path") or ""
        if not path:
            return
        try:
            common.open_path(path)
        except Exception as exc:  # noqa: BLE001
            messagebox.showwarning("无法打开", str(exc), parent=self)
            return
        self.log_line("已打开：%s" % path)
        self.app.set_status("已打开：%s" % path)

    def _copy_field_path(self):
        copy_text(self, self._target().get("path") or "")

    def _copy_field_name(self):
        copy_text(self, self._target().get("name") or "")

    # ------------------------------------------------------------ 勾选
    def _on_click(self, event):
        region = self.tree.identify("region", event.x, event.y)
        column = self.tree.identify_column(event.x)
        iid = self.tree.identify_row(event.y)
        if region != "cell" or not iid:
            return
        if column == "#1":
            self._toggle(iid)

    def _toggle(self, iid):
        row = self.row_map.get(iid)
        if not row:
            return
        row["checked"] = not row["checked"]
        values = list(self.tree.item(iid, "values"))
        values[0] = "☑" if row["checked"] else "☐"
        self.tree.item(iid, values=values)
        self._update_summary()

    def _toggle_current(self):
        for iid in self.tree.selection():
            self._toggle(iid)

    def toggle_all(self, checked: bool):
        for iid, row in self.row_map.items():
            row["checked"] = checked
            values = list(self.tree.item(iid, "values"))
            values[0] = "☑" if checked else "☐"
            self.tree.item(iid, values=values)
        self._update_summary()

    def _update_summary(self):
        checked = [row for row in self.row_map.values() if row["checked"]]
        total_size = sum(row["size"] for row in checked)
        total_files = sum(row["files"] for row in checked)
        self.summary.set(
            "已选中 %d 项，共 %d 个文件，占用 %s"
            % (len(checked), total_files, common.format_bytes(total_size))
        )

    # ------------------------------------------------------------ 扫描
    def scan_all(self):
        self.set_busy(True, [self.btn_refresh, self.btn_clean, self.btn_select_all])
        self.clear_log(self.log_box)
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        targets = list(self.targets)

        def job(progress):
            results = []
            for index, target in enumerate(targets):
                progress({"phase": "start", "name": target["name"], "index": index, "total": len(targets)})
                stats = disk_cleaner.scan_target(target["path"])
                results.append({"path": target["path"], "stats": stats})
            return results

        def on_progress(payload):
            self.app.set_status(
                "正在扫描 %s（第 %d / %d 项）" % (payload["name"], payload["index"] + 1, payload["total"])
            )

        def done(results):
            self.progress.stop()
            self.progress.configure(mode="determinate", value=100)
            total_size = 0
            total_files = 0
            for index, item in enumerate(results):
                stats = item["stats"]
                iid = str(index)
                if iid not in self.row_map:
                    continue
                row = self.row_map[iid]
                row["size"] = stats["size"]
                row["files"] = stats["files"]
                values = list(self.tree.item(iid, "values"))
                values[3] = str(stats["files"])
                values[4] = common.format_bytes(stats["size"])
                self.tree.item(iid, values=values)
                total_size += stats["size"]
                total_files += stats["files"]
                self.log_line(
                    "%s：%d 个文件，%s（%s）"
                    % (row["target"]["name"], stats["files"], common.format_bytes(stats["size"]),
                       row["target"]["path"])
                )
            self.set_busy(False, [self.btn_refresh, self.btn_clean, self.btn_select_all])
            self.summary.set(
                "扫描完成：共 %d 个位置，%d 个文件，合计 %s"
                % (len(results), total_files, common.format_bytes(total_size))
            )
            self.app.set_status("垃圾扫描完成")

        def failed(exc):
            self.progress.stop()
            self.progress.configure(mode="determinate", value=0)
            self.set_busy(False, [self.btn_refresh, self.btn_clean, self.btn_select_all])
            self.log_line("扫描失败：%s" % exc)

        self.run_async(job, done, failed, on_progress)

    # ------------------------------------------------------------ 清理
    def clean_selected(self):
        checked = [(iid, row) for iid, row in self.row_map.items() if row["checked"]]
        if not checked:
            tk.messagebox.showinfo("提示", "请先勾选要清理的位置。")
            return

        total_files = sum(row["files"] for _iid, row in checked)
        total_size = sum(row["size"] for _iid, row in checked)
        confirmed = tk.messagebox.askyesno(
            "确认清理",
            "将删除以下 %d 个位置中的 %d 个文件，预计释放 %s。\n\n"
            "注意：\n"
            "1. 删除的是临时文件与缓存，属于不可恢复操作；\n"
            "2. 正在被程序占用的文件会自动跳过；\n"
            "3. 不会删除任何目录结构和个人资料。\n\n是否继续？"
            % (len(checked), total_files, common.format_bytes(total_size)),
        )
        if not confirmed:
            return

        targets = [dict(row["target"]) for _iid, row in checked]
        for iid, row in checked:
            if row["target"].get("need_admin") and not common.is_admin():
                self.log_line("提示：%s 需要管理员权限，可能存在跳过项" % row["target"]["name"])

        self.set_busy(True, [self.btn_refresh, self.btn_clean, self.btn_select_all])
        self.progress.configure(mode="determinate", value=0, maximum=len(targets))
        self.app.set_status("正在清理 ...")

        def job(progress):
            return disk_cleaner.clean_targets(targets, progress_cb=progress)

        def on_progress(payload):
            self.progress["value"] = payload["index"]
            detail = payload.get("detail")
            if detail:
                self.app.set_status(
                    "正在清理 %s：%d / %d 个文件" % (payload["name"], detail["done"], detail["total"])
                )
            else:
                self.app.set_status("已完成 %s" % payload["name"])

        def done(summary):
            for result in summary["results"]:
                self.log_line(
                    "%s：删除 %d 个，跳过 %d 个，释放 %s"
                    % (result["name"], result["deleted"], result["failed"],
                       common.format_bytes(result["freed"]))
                )
                for error in result["errors"]:
                    self.log_line("    跳过：%s" % error)
            self.log_line(
                "合计：删除 %d 个文件，跳过 %d 个，释放 %s"
                % (summary["deleted"], summary["failed"], common.format_bytes(summary["freed"]))
            )
            self.set_busy(False, [self.btn_refresh, self.btn_clean, self.btn_select_all])
            self.app.set_status("垃圾清理完成")
            self.load_targets_light()

        def failed(exc):
            self.set_busy(False, [self.btn_refresh, self.btn_clean, self.btn_select_all])
            self.log_line("清理失败：%s" % exc)

        self.run_async(job, done, failed, on_progress)

    def load_targets_light(self):
        """清理后仅重算体积，保留勾选状态。"""
        self.toggle_all(False)
        self.scan_all()

    # ------------------------------------------------------------ 其它
    def on_show(self):
        if not self.targets:
            self.load_targets()

    def log_line(self, message: str):
        self.log(self.log_box, message)
