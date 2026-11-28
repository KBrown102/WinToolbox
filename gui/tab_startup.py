# -*- coding: utf-8 -*-
"""开机启动项管理页。"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from gui.base import BaseTab
from gui.widgets import attach_tree_menu, copy_text
from modules import common, startup_manager


class StartupTab(BaseTab):
    def __init__(self, master, app=None):
        super().__init__(master, app)
        self.all_items = []
        self._filtered = []
        self._build()
        self.refresh()

    # ------------------------------------------------------------ 界面
    def _build(self):
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x")

        self.btn_refresh = ttk.Button(toolbar, text="刷新启动项", command=self.refresh)
        self.btn_refresh.pack(side="left")

        self.var_only_enabled = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            toolbar,
            text="仅显示已启用",
            variable=self.var_only_enabled,
            command=self.apply_filter,
        ).pack(side="left", padx=12)

        self.btn_enable = ttk.Button(toolbar, text="启用", command=self.enable)
        self.btn_enable.pack(side="right")
        self.btn_disable = ttk.Button(toolbar, text="禁用", command=self.disable)
        self.btn_disable.pack(side="right", padx=6)
        self.btn_delete = ttk.Button(toolbar, text="删除", command=self.remove)
        self.btn_delete.pack(side="right")
        self.btn_add = ttk.Button(toolbar, text="添加启动项", command=self.add)
        self.btn_add.pack(side="right", padx=6)

        columns = ("状态", "名称", "启动命令", "来源")
        container, self.tree = self.make_tree(
            self, columns, widths=(90, 240, 520, 260), height=16, with_icon=True
        )
        container.pack(fill="both", expand=True, pady=(10, 0))
        self.tree.tag_configure("disabled", foreground="#8a8a8a")
        attach_tree_menu(self.tree, self._menu_items)

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", pady=(8, 0))
        self.summary = tk.StringVar(value="")
        ttk.Label(bottom, textvariable=self.summary).pack(side="left")

        log_frame, self.log_box = self.make_log(self, height=6)
        log_frame.pack(fill="both", expand=True, pady=(6, 0))

        ttk.Label(
            self,
            text="说明：禁用是可逆操作，注册表项会被备份到工具箱自己的备份键，启动文件夹项会移动到备份目录，随时可启用还原。",
        ).pack(anchor="w", pady=(6, 0))

    # ------------------------------------------------------------ 数据
    def refresh(self):
        self.set_busy(True, [self.btn_refresh, self.btn_enable, self.btn_disable, self.btn_delete])
        self.app.set_status("正在读取启动项 ...")

        def job(_progress):
            return startup_manager.list_items()

        def done(items):
            self.all_items = items
            self.apply_filter()
            self.set_busy(False, [self.btn_refresh, self.btn_enable, self.btn_disable, self.btn_delete])
            self.app.set_status("启动项已刷新")
            self.log_line("共读取到 %d 个启动项" % len(items))

        def failed(exc):
            self.set_busy(False, [self.btn_refresh, self.btn_enable, self.btn_disable, self.btn_delete])
            self.log_line("读取启动项失败：%s" % exc)

        self.run_async(job, done, failed)

    def on_show(self):
        self.refresh()

    def apply_filter(self):
        only_enabled = self.var_only_enabled.get()
        items = [item for item in self.all_items if (item["enabled"] or not only_enabled)]

        self.tree.delete(*self.tree.get_children())
        for index, item in enumerate(items):
            icon = self.icons.for_command(item.get("command"))
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                image=icon,
                tags=("disabled",) if not item["enabled"] else (),
                values=(
                    "已启用" if item["enabled"] else "已禁用",
                    item["name"],
                    item.get("command", ""),
                    item.get("label", ""),
                ),
            )
        self._filtered = items
        enabled = sum(1 for item in items if item["enabled"])
        self.summary.set("共 %d 项（已启用 %d 项，已禁用 %d 项）" % (len(items), enabled, len(items) - enabled))

    def _selected_item(self):
        selection = self.tree.selection()
        if not selection:
            return None
        try:
            return self._filtered[int(selection[0])]
        except (ValueError, IndexError):
            return None

    # ------------------------------------------------------------ 右键菜单
    def _item_exe(self, item):
        from modules.icon_extract import parse_command_exe

        return parse_command_exe(item.get("command") or "")

    def _menu_items(self):
        item = self._selected_item()
        if item is None:
            return []
        exe = self._item_exe(item)
        enabled = bool(item.get("enabled"))
        return [
            ("启用该启动项", None if enabled else self.enable),
            ("禁用该启动项", self.disable if enabled else None),
            ("删除该启动项", self.remove),
            None,
            ("打开文件所在位置", (lambda: self._reveal(exe)) if exe else None),
            ("启动该程序", (lambda: self._launch(exe)) if exe else None),
            None,
            ("复制启动命令", lambda: copy_text(self, item.get("command") or "")),
            ("复制名称", lambda: copy_text(self, item.get("name") or "")),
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
        self.app.set_status("已启动程序：%s" % exe)

    # ------------------------------------------------------------ 操作
    def disable(self):
        item = self._selected_item()
        if item is None:
            messagebox.showinfo("提示", "请先选择一个启动项。", parent=self)
            return
        if not item["enabled"]:
            messagebox.showinfo("提示", "该启动项已经处于禁用状态。", parent=self)
            return
        if not messagebox.askyesno(
            "确认禁用",
            "禁用启动项：%s\n\n该操作可逆，禁用后可随时重新启用。是否继续？" % item["name"],
            parent=self,
        ):
            return

        result = startup_manager.disable_item(item)
        if result["ok"]:
            self.log_line("已禁用：%s" % item["name"])
        else:
            self.log_line("禁用失败：%s（%s）" % (item["name"], result["reason"]))
            messagebox.showerror("禁用失败", result["reason"], parent=self)
        self.refresh()

    def enable(self):
        item = self._selected_item()
        if item is None:
            messagebox.showinfo("提示", "请先选择一个启动项。", parent=self)
            return
        if item["enabled"]:
            messagebox.showinfo("提示", "该启动项已经处于启用状态。", parent=self)
            return

        result = startup_manager.enable_item(item)
        if result["ok"]:
            self.log_line("已启用：%s" % item["name"])
        else:
            self.log_line("启用失败：%s（%s）" % (item["name"], result["reason"]))
            messagebox.showerror("启用失败", result["reason"], parent=self)
        self.refresh()

    def remove(self):
        item = self._selected_item()
        if item is None:
            messagebox.showinfo("提示", "请先选择一个启动项。", parent=self)
            return
        if not messagebox.askyesno(
            "确认删除",
            "永久删除启动项：%s\n\n该操作不可撤销（注册表项将被移除），是否继续？" % item["name"],
            parent=self,
        ):
            return
        result = startup_manager.delete_item(item)
        if result["ok"]:
            self.log_line("已删除：%s" % item["name"])
        else:
            self.log_line("删除失败：%s（%s）" % (item["name"], result["reason"]))
            messagebox.showerror("删除失败", result["reason"], parent=self)
        self.refresh()

    def add(self):
        dialog = tk.Toplevel(self)
        dialog.title("添加启动项")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        dialog.resizable(False, False)

        ttk.Label(dialog, text="名称：").grid(row=0, column=0, sticky="e", padx=8, pady=8)
        var_name = tk.StringVar()
        ttk.Entry(dialog, textvariable=var_name, width=46).grid(row=0, column=1, padx=8, pady=8)

        ttk.Label(dialog, text="命令：").grid(row=1, column=0, sticky="e", padx=8, pady=8)
        var_command = tk.StringVar()

        command_row = ttk.Frame(dialog)
        command_row.grid(row=1, column=1, sticky="w")
        ttk.Entry(command_row, textvariable=var_command, width=34).pack(side="left")

        def browse():
            path = filedialog.askopenfilename(parent=dialog, title="选择要开机启动的程序")
            if path:
                var_command.set('"%s"' % path)

        ttk.Button(command_row, text="浏览程序", command=browse).pack(side="left", padx=6)

        ttk.Label(dialog, text="作用范围：").grid(row=2, column=0, sticky="e", padx=8, pady=8)
        var_scope = tk.StringVar(value="HKCU")
        scope_row = ttk.Frame(dialog)
        scope_row.grid(row=2, column=1, sticky="w")
        ttk.Radiobutton(scope_row, text="当前用户（无需管理员）", variable=var_scope, value="HKCU").pack(side="left")
        ttk.Radiobutton(scope_row, text="所有用户（需管理员）", variable=var_scope, value="HKLM").pack(side="left", padx=10)

        def submit():
            result = startup_manager.add_item(var_name.get(), var_command.get(), var_scope.get())
            if result["ok"]:
                self.log_line("已添加启动项：%s" % var_name.get())
                dialog.destroy()
                self.refresh()
            else:
                messagebox.showerror("添加失败", result["reason"], parent=dialog)

        buttons = ttk.Frame(dialog)
        buttons.grid(row=3, column=0, columnspan=2, pady=(0, 12))
        ttk.Button(buttons, text="确定", command=submit).pack(side="left", padx=6)
        ttk.Button(buttons, text="取消", command=dialog.destroy).pack(side="left")

    def log_line(self, message: str):
        self.log(self.log_box, message)
