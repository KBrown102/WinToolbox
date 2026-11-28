# -*- coding: utf-8 -*-
"""更新弹窗：配置更新源、检查新版本、下载并安装。

网络与安装动作都在 modules/updater.py 里，这里只负责界面与线程调度
（所有 UI 改动都通过 `after` 回到主线程，避免 Tk 跨线程崩）。
"""

import os
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from gui import theme
from gui.theme import C
from gui.widgets import RoundedButton
from modules import appinfo, updater


class UpdateDialog(tk.Toplevel):
    """非 24 小时常驻的检查更新窗口。"""

    def __init__(self, master, on_quit=None):
        super().__init__(master)
        self._on_quit = on_quit
        self._info = None
        self._busy = False
        self._cancel = False
        self._worker = None
        self._installer_path = ""
        self._dl_t0 = time.time()
        self._dl_base = 0

        self.title("检查更新 · %s" % appinfo.APP_VERSION)
        self.configure(bg=C.CARD)
        self.geometry("720x600")
        self.minsize(640, 520)
        try:
            self.transient(master)
        except tk.TclError:
            pass
        self._build()
        self._load_state()
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    # ------------------------------------------------------------ 布局
    def _build(self):
        head = tk.Frame(self, bg=C.HEADER, height=theme.px(56))
        head.pack(fill="x")
        tk.Label(
            head, text="版本与自动更新", bg=C.HEADER, fg=C.TEXT,
            font=(theme.FONT, 13, "bold"), bd=0,
        ).place(x=theme.px(18), y=theme.px(10))
        self.version_label = tk.Label(
            head, text="当前版本 %s" % appinfo.APP_VERSION, bg=C.HEADER, fg=C.TEXT_DIM,
            font=theme.font(9), bd=0,
        )
        self.version_label.place(x=theme.px(18), y=theme.px(34))

        # 底部按钮先占住底边，否则中间的可伸缩区域会把它挤没
        foot = tk.Frame(self, bg=C.CARD, padx=theme.px(18), pady=theme.px(12))
        foot.pack(fill="x", side="bottom")
        self.status = tk.Label(foot, text="", bg=C.CARD, fg=C.TEXT_MUTED, font=theme.font(9),
                               bd=0, anchor="w")
        self.status.pack(side="left")

        self.close_button = RoundedButton(foot, "关闭", self.destroy)
        self.close_button.pack(side="right", padx=(theme.px(8), 0))
        self.install_button = RoundedButton(foot, "下载并安装", self._download_and_install,
                                            accent=True, disabled=True)
        self.install_button.pack(side="right", padx=(theme.px(8), 0))
        self.skip_button = RoundedButton(foot, "跳过此版本", self._skip_version, disabled=True)
        self.skip_button.pack(side="right", padx=(theme.px(8), 0))
        self.check_button = RoundedButton(foot, "立即检查", self.check_now, accent=True)
        self.check_button.pack(side="right")

        body = tk.Frame(self, bg=C.CARD, padx=theme.px(18), pady=theme.px(14))
        body.pack(fill="both", expand=True)

        # 更新源（内置，不给改）+ 自动检查
        form = tk.Frame(body, bg=C.CARD)
        form.pack(fill="x")
        tk.Label(form, text="更新源（内置，跟着程序版本走）", bg=C.CARD, fg=C.TEXT_DIM,
                 font=theme.font(9), bd=0).grid(row=0, column=0, sticky="w", pady=(0, theme.px(4)))
        self.repo_label = tk.Label(
            form, text="", bg=C.INPUT, fg=C.TEXT, font=theme.font(10), bd=0,
            anchor="w", padx=theme.px(8), pady=theme.px(6),
        )
        self.repo_label.grid(row=1, column=0, sticky="ew", padx=(0, theme.px(8)))
        self.open_page_button = RoundedButton(form, "打开发布页", self._open_release_page)
        self.open_page_button.grid(row=1, column=1, sticky="e")
        form.columnconfigure(0, weight=1)

        options = tk.Frame(body, bg=C.CARD)
        options.pack(fill="x", pady=(theme.px(12), 0))
        self.auto_var = tk.BooleanVar(value=True)
        self.auto_check = tk.Checkbutton(
            options, text="启动时和运行中自动检查更新", variable=self.auto_var, command=self._toggle_auto,
            bg=C.CARD, fg=C.TEXT, selectcolor=C.INPUT, activebackground=C.CARD,
            activeforeground=C.TEXT, bd=0, font=theme.font(9), highlightthickness=0,
        )
        self.auto_check.pack(side="left")
        tk.Label(options, text="间隔（小时）", bg=C.CARD, fg=C.TEXT_DIM,
                 font=theme.font(9), bd=0).pack(side="left", padx=(theme.px(16), theme.px(6)))
        self.interval_var = tk.StringVar(value="24")
        interval_entry = tk.Entry(
            options, textvariable=self.interval_var, width=5, bg=C.INPUT, fg=C.TEXT, bd=0,
            insertbackground=C.TEXT, font=theme.font(9), relief="flat", justify="center",
        )
        interval_entry.pack(side="left", ipady=theme.px(3))
        interval_entry.bind("<Return>", lambda _e: self._save_interval())
        self.save_interval_button = RoundedButton(options, "保存", self._save_interval,
                                                 padding=(10, 5))
        self.save_interval_button.pack(side="left", padx=theme.px(6))
        self.last_label = tk.Label(options, text="", bg=C.CARD, fg=C.TEXT_MUTED,
                                   font=theme.font(9), bd=0)
        self.last_label.pack(side="right")

        # 结果摘要
        self.headline = tk.Label(body, text="还没检查", bg=C.CARD, fg=C.TEXT,
                                 font=(theme.FONT, 11, "bold"), bd=0, anchor="w", justify="left")
        self.headline.pack(fill="x", pady=(theme.px(14), theme.px(2)))
        self.sub = tk.Label(body, text="", bg=C.CARD, fg=C.TEXT_DIM, font=theme.font(9),
                            bd=0, anchor="w", justify="left", wraplength=theme.px(650))
        self.sub.pack(fill="x")

        # 发布说明
        tk.Label(body, text="发布说明", bg=C.CARD, fg=C.TEXT_MUTED, font=theme.font(9),
                 bd=0, anchor="w").pack(fill="x", pady=(theme.px(10), theme.px(4)))
        notes_box = tk.Frame(body, bg=C.INPUT)
        notes_box.pack(fill="both", expand=True)
        self.notes = tk.Text(
            notes_box, bg=C.INPUT, fg=C.TEXT_DIM, bd=0, relief="flat", wrap="word",
            font=theme.font(9), insertbackground=C.TEXT, padx=theme.px(10), pady=theme.px(8),
        )
        self.notes.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(notes_box, orient="vertical", command=self.notes.yview)
        scroll.pack(side="right", fill="y")
        self.notes.configure(yscrollcommand=scroll.set, state="disabled")

        # 进度条
        self.progress = ttk.Progressbar(body, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(theme.px(10), 0))

    # ------------------------------------------------------------ 状态
    def _load_state(self):
        conf = updater.state()
        self.repo_label.configure(text=updater.repo_name() or "（内置源为空，不检查）")
        self.auto_var.set(bool(conf.get("auto", True)))
        try:
            self.interval_var.set(str(int(conf.get("interval_hours") or 24)))
        except (TypeError, ValueError):
            self.interval_var.set("24")
        self.last_label.configure(text="上次检查：%s" % updater.last_check_text())
        if updater.installed_by_setup():
            self.version_label.configure(
                text="当前版本 %s · 安装版（%s）" % (appinfo.APP_VERSION, self._install_dir()))
        else:
            self.version_label.configure(text="当前版本 %s · 便携版" % appinfo.APP_VERSION)

    def _install_dir(self):
        exe = os.path.abspath(sys.executable)
        return os.path.dirname(exe) if exe else ""


    def _toggle_auto(self):
        updater.toggled_auto(self.auto_var.get())

    def _save_interval(self):
        if updater.set_interval(self.interval_var.get()):
            self.status.configure(text="检查间隔已设为 %s 小时" % self.interval_var.get())
        else:
            messagebox.showwarning("数值不对", "间隔填 1~720 之间的整数小时", parent=self)

    def _open_release_page(self):
        repo = updater.repo_name()
        if repo:
            webbrowser.open(updater.RELEASE_PAGE % repo)
        else:
            self.status.configure(text="内置更新源是空的，发布页没地址")

    # ------------------------------------------------------------ 检查
    def check_now(self):
        if self._busy:
            return
        repo = updater.repo_name()
        self._set_busy(True, "正在查 GitHub…")
        self._info = None

        def work():
            info = updater.check(repo)
            updater.mark_checked()
            self.after(0, lambda: self._on_checked(info))

        self._worker = threading.Thread(target=work, daemon=True)
        self._worker.start()

    def _on_checked(self, info):
        self._set_busy(False, "")
        self._info = info
        self.last_label.configure(text="上次检查：%s" % updater.last_check_text())
        if not info.get("ok"):
            self.headline.configure(text="检查失败", fg=C.WARN)
            self.sub.configure(text=str(info.get("error") or "未知错误"))
            self._set_notes("")
            self.install_button.disable()
            self.skip_button.disable()
            return
        notes = info.get("notes") or "（这个版本没有写发布说明）"
        self._set_notes(notes)
        if info.get("has_update"):
            self.headline.configure(text="发现新版本 %s（当前 %s）" % (info["version"], appinfo.APP_VERSION),
                                    fg=C.ACCENT_LIGHT)
            asset = info.get("asset") or {}
            size = float(asset.get("size") or 0)
            summary = "安装包 %s · %.1f MB · 发布于 %s" % (
                asset.get("name") or "-", size / (1024 * 1024), (info.get("published_at") or "")[:10])
            self.sub.configure(text=summary)
            self.install_button.enable()
            self.skip_button.enable()
            self.status.configure(text="点「下载并安装」会自动下载、校验并调起安装包")
        else:
            self.headline.configure(text="已是最新版本（%s）" % appinfo.APP_VERSION, fg=C.OK)
            self.sub.configure(text="GitHub 上最新的 release 是 %s" % (info.get("version") or "-"))
            self.install_button.disable()
            self.skip_button.disable()
            self.status.configure(text="")

    def _set_notes(self, text):
        self.notes.configure(state="normal")
        self.notes.delete("1.0", "end")
        self.notes.insert("1.0", text)
        self.notes.configure(state="disabled")

    def _set_busy(self, busy, message):
        self._busy = busy
        if busy:
            self.check_button.disable()
            self.status.configure(text=message)
            self.progress.configure(value=0)
        elif message:
            self.status.configure(text=message)
        else:
            self.check_button.enable()

    # ------------------------------------------------------------ 下载安装
    def _download_and_install(self):
        if self._busy or not self._info:
            return
        asset = self._info.get("asset") or {}
        if not asset:
            messagebox.showwarning("没有安装包", "这个 release 里没找到安装包。", parent=self)
            return
        size = float(asset.get("size") or 0) / (1024 * 1024)
        if not messagebox.askyesno(
            "下载并安装",
            "将下载 %s（约 %.1f MB），校验通过后启动安装包；\n本程序会先退出，装完由安装包重新打开。\n是否继续？"
            % (asset.get("name"), size),
            parent=self,
        ):
            return
        self._cancel = False
        self._dl_t0 = time.time()
        self._dl_base = updater.partial_size(asset)
        self._set_busy(True, "正在下载…")
        self.install_button.disable()

        def on_progress(done, total):
            percent = int(done * 100 / total) if total else 0
            self.after(0, lambda: self._on_progress(percent, done, total))

        def work():
            ok, path, error = updater.download(asset, progress=on_progress)
            self.after(0, lambda: self._on_downloaded(ok, path, error))

        self._worker = threading.Thread(target=work, daemon=True)
        self._worker.start()

    def _on_progress(self, percent, done, total):
        self.progress.configure(value=percent)
        elapsed = max(0.1, time.time() - self._dl_t0)
        rate = (done - self._dl_base) / elapsed / 1024
        text = "正在下载 %d%%（%.1f / %.1f MB）· %.0f KB/s" % (
            percent, done / (1024 * 1024), (total or done) / (1024 * 1024), rate)
        if elapsed > 15 and rate < 40:
            text += "，网速很慢，可以先去组件中心开 GitHub 加速再重试（已下载的部分会续传）"
        self.status.configure(text=text)

    def _on_downloaded(self, ok, path, error):
        self._set_busy(False, "")
        if not ok:
            self.progress.configure(value=0)
            self.status.configure(text=str(error))
            self.install_button.enable()
            return
        self._installer_path = path
        self.status.configure(text="已下载并校验：%s" % os.path.basename(path))
        target_version = str((self._info or {}).get("version") or "?")
        if not messagebox.askyesno(
            "安装",
            "安装包已下载好（%s，目标版本 %s）。\n点「是」会启动安装程序并先关闭本程序。"
            % (os.path.basename(path), target_version),
            parent=self,
        ):
            self.install_button.enable()
            return
        started, message = updater.install(path)
        if not started:
            messagebox.showerror("启动安装包失败", message, parent=self)
            self.install_button.enable()
            return
        self.status.configure(text="安装程序已启动，本程序退出")
        if callable(self._on_quit):
            self.after(400, self._on_quit)

    def _skip_version(self):
        if not self._info:
            return
        updater.skip_version(self._info.get("version"))
        self.status.configure(text="已跳过 %s，自动检查不再提示（手动检查仍会显示）"
                              % self._info.get("version"))
        self.skip_button.disable()
