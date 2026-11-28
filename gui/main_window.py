# -*- coding: utf-8 -*-
"""主窗口：玻璃拟态布局 + 六个功能页导航。

布局结构（自下而上）：
    GlassScene（窗口背景：渐变 + 弥散光斑）
        ├─ GlassFrame 顶栏（应用图标 / 标题 / 权限徽标 / 操作按钮）
        ├─ GlassFrame 侧边导航（圆角图标卡片导航项）
        ├─ GlassFrame 内容区（承载六个功能页）
        └─ GlassFrame 状态栏
"""

import os
import sys
import threading
import tkinter as tk

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import psutil  # noqa: E402

from modules import autostart, common, paths  # noqa: E402
from modules import settings as component_settings  # noqa: E402
from modules import plugins_host  # noqa: E402
from modules.tray import TrayIcon  # noqa: E402
from gui import theme  # noqa: E402
from gui.theme import C  # noqa: E402
from gui.frameless import FramelessWindow, set_title_text  # noqa: E402
from gui.window_controls import WindowControls  # noqa: E402
from gui.widgets import GlassFrame, GlassScene, ImageCache, IconStore, NavButton, RoundedButton  # noqa: E402
from gui.tab_memory import MemoryTab  # noqa: E402
from gui.tab_disk import DiskTab  # noqa: E402
from gui.tab_process import ProcessTab  # noqa: E402
from gui.tab_uninstall import UninstallTab  # noqa: E402
from gui.tab_startup import StartupTab  # noqa: E402
from gui.tab_widgets import WidgetsTab  # noqa: E402

from modules import appinfo  # noqa: E402

APP_TITLE = appinfo.APP_TITLE
APP_VERSION = appinfo.APP_VERSION


class MainWindow:
    """应用主窗口。"""

    def __init__(self, root: tk.Tk, instance=None):
        self.root = root
        self._instance = instance
        root.title("%s %s" % (APP_TITLE, APP_VERSION))
        root.geometry("1180x760")
        root.minsize(1020, 660)

        theme.init(root)
        self._apply_window_icon()

        # 无边框窗口：自绘标题栏按钮，接管拖动 / 最大化 / 最小化 / 边缘缩放
        self.frameless = FramelessWindow(root, min_width=1020, min_height=660)
        self.frameless.apply()
        set_title_text(root, "%s %s" % (APP_TITLE, APP_VERSION))

        self.icons = IconStore(root, size=16)
        self.image_cache = ImageCache(root)
        self._pages = []
        self._current = None
        self._tray = None
        self._tray_notified = False
        self._metrics_on = False
        self._metrics_job = None

        self._build_scene()
        self._build_header()
        self._build_sidebar()
        self._build_content()
        self._build_status_bar()
        self._build_window_controls()
        self._bind_shortcuts()
        self._bind_window_behaviour()
        self._apply_backdrop()
        self.frameless.center()
        # 打包运行时窗口映射较慢，事件循环启动后再居中一次，避免停在屏幕左上角
        self.root.after(150, self.frameless.center)
        # 窗口完全映射后主动提升一次，避免落在桌面图标层之下被遮挡
        self.root.after(300, self._raise_window)
        self.select(self._pages[0]["key"])
        self._start_tray()
        self._start_components()
        self.root.after(1800, self._auto_update_check)

    # ------------------------------------------------------------ 窗口装饰
    def _apply_window_icon(self):
        ico = paths.resource_path(*paths.APP_ICON_ICO.split("/"))
        png = paths.resource_path(*paths.APP_ICON_PNG.split("/"))
        try:
            if os.path.isfile(ico):
                self.root.iconbitmap(default=ico)
        except tk.TclError:
            pass
        try:
            if os.path.isfile(png):
                self._window_icon = tk.PhotoImage(master=self.root, file=png)
                self.root.iconphoto(True, self._window_icon)
        except tk.TclError:
            pass

    def _apply_backdrop(self):
        """尝试亚克力模糊 + 圆角透明；失败时静默退化为纯色玻璃。"""
        acrylic = theme.enable_acrylic(self.root)
        if acrylic:
            theme.enable_transparent_corners(self.root, True)

    # ------------------------------------------------------------ 窗口控件
    def _build_window_controls(self):
        """在标题栏右侧自绘 最小化 / 最大化 / 关闭 三个按钮。"""
        self.controls = WindowControls(
            self.header.inner,
            bg_color=C.HEADER,
            on_minimize=self.frameless.minimize,
            on_toggle=self.toggle_maximize,
            on_close=self.hide_to_tray,
        )
        self.controls.place(relx=1.0, x=-theme.px(6), y=theme.px(4), anchor="ne")

    def _bind_window_behaviour(self):
        """把标题栏区域变成可拖动区，并给内容区绑定四边缩放。"""
        header = self.header
        draggable = [header, header.inner, header.canvas]
        for child in header.inner.winfo_children():
            if isinstance(child, tk.Label):
                draggable.append(child)
        self.frameless.bind_drag(*draggable)
        self.frameless.bind_resize(self.scene)
        # Alt+F4 / 系统关闭请求统一走“收到托盘”，避免进程残留
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

    def toggle_maximize(self):
        self.frameless.toggle_maximize()
        self.controls.set_maximized(self.frameless.maximized)

    # ------------------------------------------------------------ 组件（插件化）
    def _start_components(self):
        """按 plugins 目录里的 manifest 启动各组件，不再写死具体组件类。"""
        config = component_settings.load_config()
        self.components = {}
        hooks = {
            "low_space_alert": self._on_low_space_alert,
            "notify_shelf": self._notify_shelf,
            "accel_result": self._accel_result,
        }
        self.plugin_errors = plugins_host.errors()
        for plugin in plugins_host.plugins():
            if not plugin.has_manager:
                continue
            try:
                manager = plugins_host.create_manager(plugin, self.root, hooks)
            except Exception as exc:  # noqa: BLE001
                self.plugin_errors.append((plugin.id, "创建失败：%s" % exc))
                continue
            if manager is None:
                continue
            self.components[plugin.id] = manager
            try:
                manager.apply(config.get(plugin.section) or {})
            except Exception as exc:  # noqa: BLE001
                self.plugin_errors.append((plugin.id, "启动失败：%s" % exc))

        # 兼容旧引用（托盘菜单、详情页、冒烟脚本都还在用这些名字）
        self.monitor = self.components.get("space_watch")
        self.shelf = self.components.get("shelf")
        self.github_accel = self.components.get("github_accel")
        self.steam_accel = self.components.get("steam_accel")

    def _stop_components(self):
        for plugin_id, manager in list(getattr(self, "components", {}).items()):
            try:
                manager.stop()
            except Exception:  # noqa: BLE001
                pass
            self.components[plugin_id] = manager

    def apply_component_config(self):
        """组件中心页保存后调用：按插件清单逐个重应用配置。"""
        config = component_settings.load_config()
        for plugin_id, manager in list(getattr(self, "components", {}).items()):
            section = config.get(plugin_id) or {}
            try:
                manager.apply(section)
            except Exception as exc:  # noqa: BLE001
                self.plugin_errors.append((plugin_id, "应用失败：%s" % exc))
            if hasattr(manager, "relay_error"):
                self._maybe_take_over_fastgithub(plugin_id, manager, section)

    def _maybe_take_over_fastgithub(self, key, manager, section):
        """443 被 FastGithub 占着时问一句，确认后强关它再重试一次。"""
        error = getattr(manager, "relay_error", None)
        if not error or "FastGithub" not in error:
            return
        try:
            widgets = self._page("widgets")
        except Exception:  # noqa: BLE001
            return
        if not hasattr(widgets, "_accel_offer_takeover"):
            return
        if widgets._accel_offer_takeover(error):
            manager.apply(section)

    def _accel_result(self):
        """加速器后台测速写完 hosts 后回调：刷新组件中心状态。"""
        try:
            widgets = self._page("widgets")
            widgets._update_status_texts()
        except Exception:  # noqa: BLE001
            pass

    def _on_low_space_alert(self, free_gb, threshold_gb, path):
        """低空间提醒：托盘通知 + 状态栏提示。"""
        message = (
            "%s 剩余空间不足：%.1f GB（阈值 %.1f GB）。\n"
            "建议清理磁盘：垃圾清理页 / 喊 AI 按清理清单卡处理。"
            % (path, free_gb, threshold_gb)
        )
        if self._tray is not None:
            self._tray.notify(message, APP_TITLE)
        self.set_status("磁盘空间不足：%s 剩余 %.1f GB" % (path, free_gb))
        if getattr(self, "monitor", None) is not None:
            component_settings.mark_alerted(component_settings.load_config())

    def _notify_shelf(self, title, message):
        """笺签组件提醒（项目变化 / 导出结果）：优先托盘通知，其次状态栏。"""
        if self._tray is not None:
            self._tray.notify(message, title)
        self.set_status("%s：%s" % (title, message))

    # ------------------------------------------------------------ 托盘
    def _start_tray(self):
        self._tray = TrayIcon(
            self.root,
            tooltip="%s %s" % (APP_TITLE, APP_VERSION),
            actions={
                "show": self.show_window,
                "hide": self.hide_to_tray,
                "memory": self._tray_memory_clean,
                "exit": self.quit_app,
                "metrics": self._toggle_tray_metrics,
                "autostart": self._toggle_autostart,
                "shelf_toggle": lambda: self._shelf_action("toggle"),
                "shelf_refresh": lambda: self._shelf_action("refresh"),
                "shelf_export": lambda: self._shelf_action("export_json"),
                "shred": self._open_shredder,
            },
            checkers={
                "metrics": lambda: self._metrics_on,
                "autostart": autostart.is_enabled,
            },
            # 便签动作并入主托盘（不再单独占一个右下角图标）
            extra_menus=[
                ("显示 / 隐藏全部便签", "shelf_toggle"),
                ("立即刷新便签", "shelf_refresh"),
                ("导出便签清单 JSON", "shelf_export"),
                ("文件粉碎…", "shred"),
            ],
        )
        if self._tray.start():
            self.set_status("就绪 · 已启用右下角托盘图标（关闭窗口将最小化到托盘）")
        else:
            self.set_status("就绪 · 未检测到托盘依赖 pystray，仅窗口模式运行")

    def _shelf_action(self, name):
        """托盘便签菜单回调：便签组件未启用时静默忽略。"""
        shelf = getattr(self, "shelf", None)
        if shelf is None:
            return
        try:
            getattr(shelf, name)()
        except Exception:  # noqa: BLE001
            pass

    def _open_shredder(self):
        """托盘菜单「文件粉碎…」：不开主界面也能碎。"""
        from gui import shred_window
        shred_window.open_window(master=self.root)
        self.set_status("已打开文件粉碎窗口 · 也可以在资源管理器里右键调用")

    def _toggle_tray_metrics(self):
        """托盘菜单：开关 CPU/内存占用显示。"""
        self._metrics_on = not self._metrics_on
        if self._metrics_on:
            psutil.cpu_percent(None)  # 预热，避免首帧恒为 0
            self._tray_metrics_tick()
            self.set_status("托盘已开启 CPU/内存占用显示（图标为 CPU%，底部细条为内存）")
        else:
            if self._metrics_job is not None:
                try:
                    self.root.after_cancel(self._metrics_job)
                except tk.TclError:
                    pass
                self._metrics_job = None
            self._tray.reset_image()
            self._tray.set_tooltip("%s %s" % (APP_TITLE, APP_VERSION))
            self.set_status("托盘已关闭 CPU/内存占用显示")
        self._tray.refresh_menu()

    def _tray_metrics_tick(self):
        if not self._metrics_on or self._tray is None:
            return
        try:
            cpu = psutil.cpu_percent(None)
            mem = psutil.virtual_memory()
        except Exception:  # noqa: BLE001
            return
        tooltip = "CPU %d%% · 内存 %d%%（%.1f/%.1f GB）" % (
            round(cpu),
            round(mem.percent),
            mem.used / 1024 ** 3,
            mem.total / 1024 ** 3,
        )
        self._tray.update_metrics(cpu, mem.percent, tooltip)
        try:
            self._metrics_job = self.root.after(2000, self._tray_metrics_tick)
        except tk.TclError:
            self._metrics_job = None

    def _toggle_autostart(self):
        """托盘菜单：开关开机自启（写入/移除当前用户 Run 项）。"""
        target = not autostart.is_enabled()
        ok = autostart.set_enabled(target)
        if not ok:
            self.set_status("开机自启设置失败：注册表 Run 项不可写")
        elif target:
            self.set_status("已开启开机自启：%s" % autostart.launch_command())
        else:
            self.set_status("已关闭开机自启")
        self._tray.refresh_menu()

    def _raise_window(self):
        """启动 / 唤起后提升窗口层级，防止被桌面图标层遮挡。"""
        try:
            self.frameless.show()
        except Exception:  # noqa: BLE001
            pass

    def show_window(self):
        """显示主窗口并置前（托盘双击、二次启动唤起时调用）。"""
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        except tk.TclError:
            return
        self.frameless.show()
        # 重新映射需要一点时间，Z 序可能再次回落，延时再兜底提升一次
        self.root.after(120, self._raise_window)
        self.controls.set_maximized(self.frameless.maximized)

    def hide_to_tray(self):
        """关闭按钮：收进托盘而不是退出进程。"""
        try:
            self.root.withdraw()
        except tk.TclError:
            return
        if self._tray is not None and self._tray.icon is not None and not self._tray_notified:
            self._tray_notified = True
            self._tray.notify("程序仍在后台运行，双击托盘图标可重新打开窗口。", APP_TITLE)

    def _tray_memory_clean(self):
        self.show_window()
        self.select("memory")
        page = self._page("memory")
        if page is not None and hasattr(page, "refresh"):
            page.refresh()

    def quit_app(self):
        """真正退出：停掉组件、托盘图标后销毁窗口。"""
        if getattr(self, "_update_dialog", None) is not None:
            try:
                if self._update_dialog.winfo_exists():
                    self._update_dialog.destroy()
            except tk.TclError:
                pass
            self._update_dialog = None
        if self._metrics_job is not None:
            try:
                self.root.after_cancel(self._metrics_job)
            except tk.TclError:
                pass
            self._metrics_job = None
        self._metrics_on = False
        self._stop_components()
        if self._tray is not None:
            # pystray.stop() 会同步移除通知区图标，不做这一步会留下“死托盘”
            self._tray.stop()
        try:
            self.root.quit()  # 结束 mainloop，确保后续收尾代码一定被执行
        except tk.TclError:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def shutdown(self):
        """完整退出（供“以管理员身份重启”使用）。

        先交出单例锁再关窗口：提权后的新实例启动时会抢锁，
        如果本实例仍占着锁，新实例就会把自己判成重复实例而退出，
        结果就是两个实例（两个托盘图标）并存。
        """
        if self._instance is not None:
            try:
                self._instance.release()
            except Exception:  # noqa: BLE001
                pass
        self.quit_app()

    def close_tray(self):
        """兜底移除托盘图标：mainloop 以非 quit_app 路径结束时调用。"""
        if self._tray is not None:
            self._tray.stop()

    # ------------------------------------------------------------ 界面搭建
    def _build_scene(self):
        margin = theme.px(6)
        self.scene = GlassScene(self.root)
        self.scene.place(x=0, y=0, relwidth=1, relheight=1)
        self._margin = margin
        self._gap = theme.px(12)
        self._header_h = theme.px(76)
        self._status_h = theme.px(48)
        self._nav_w = theme.px(216)

    def _body_box(self):
        top = self._margin + self._header_h + self._gap
        bottom = self._gap + self._status_h + self._margin
        return top, bottom

    def _build_header(self):
        header = GlassFrame(
            self.scene,
            fill=C.HEADER,
            gradient=(C.HEADER, "#101728"),
            scene=self.scene,
            shadow=True,
        )
        header.place(x=self._margin, y=self._margin, relwidth=1, width=-2 * self._margin, height=self._header_h)
        self.header = header

        icon_path = paths.resource_path(*paths.APP_ICON_PNG.split("/"))
        if os.path.isfile(icon_path):
            try:
                icon = tk.PhotoImage(master=self.root, file=icon_path)
                factor = max(1, icon.width() // theme.px(46))
                self.header_icon = icon.subsample(factor) if factor > 1 else icon
                tk.Label(header.inner, image=self.header_icon, bg=C.HEADER, bd=0).place(
                    x=theme.px(16), y=theme.px(14)
                )
            except tk.TclError:
                pass

        text_x = theme.px(80)
        tk.Label(
            header.inner,
            text=APP_TITLE,
            bg=C.HEADER,
            fg=C.TEXT,
            font=(theme.FONT, 15, "bold"),
            bd=0,
        ).place(x=text_x, y=theme.px(14))
        tk.Label(
            header.inner,
            text="%s · 玻璃拟态界面 / 真实图标 / 右键快捷操作" % APP_VERSION,
            bg=C.HEADER,
            fg=C.TEXT_DIM,
            font=theme.font(9),
            bd=0,
        ).place(x=text_x, y=theme.px(44))

        admin = common.is_admin()
        badge_text = "管理员权限" if admin else "普通用户权限"
        badge_color = C.OK if admin else C.WARN
        self.admin_badge = tk.Label(
            header.inner,
            text="  ● %s  " % badge_text,
            bg=C.HEADER,
            fg=badge_color,
            font=theme.font(9, True),
            bd=0,
        )
        self.admin_badge.place(relx=1.0, x=-theme.px(156), y=theme.px(16), anchor="ne")

        buttons = tk.Frame(header.inner, bg=C.HEADER)
        buttons.place(relx=1.0, x=-theme.px(156), y=theme.px(40), anchor="ne")

        self.refresh_button = self._flat_button(buttons, "刷新当前页 (F5)", self.refresh_current_tab)
        self.refresh_button.pack(side="right")

        self.update_button = self._flat_button(buttons, "检查更新", self.open_update_dialog)
        self.update_button.pack(side="right", padx=(0, theme.px(8)))

        if not admin:
            self.admin_button = self._flat_button(
                buttons, "以管理员身份重启", self._restart_admin, accent=True
            )
            self.admin_button.pack(side="right", padx=(0, theme.px(8)))

    def _flat_button(self, parent, text, command, accent=False):
        return RoundedButton(
            parent,
            text=text,
            command=command,
            accent=accent,
            bg=C.HEADER,
        )

    def _build_sidebar(self):
        nav = GlassFrame(self.scene, fill=C.NAV, scene=self.scene, shadow=True)
        top, bottom = self._body_box()
        nav.place(x=self._margin, y=top, width=self._nav_w, relheight=1, height=-(top + bottom))
        self.nav = nav

        tk.Label(
            nav.inner,
            text="功能导航",
            bg=C.NAV,
            fg=C.TEXT_MUTED,
            font=theme.font(9, True),
            bd=0,
        ).pack(anchor="w", padx=theme.px(14), pady=(theme.px(14), theme.px(6)))

        definitions = [
            ("memory", "内存清理", "nav_memory.png"),
            ("disk", "垃圾清理", "nav_disk.png"),
            ("process", "进程管理", "nav_process.png"),
            ("uninstall", "应用卸载", "nav_uninstall.png"),
            ("startup", "启动项", "nav_startup.png"),
            ("widgets", "组件中心", "nav_widgets.png"),
        ]
        for index, (key, label, icon_name) in enumerate(definitions, start=1):
            icon = theme.load_asset("assets/icons/%s" % icon_name, size=theme.px(40))
            button = NavButton(
                nav.inner,
                text=label,
                icon=icon,
                command=lambda k=key: self.select(k),
                parent_fill=C.NAV,
            )
            button.pack(fill="x", padx=theme.px(10), pady=theme.px(3))
            self._pages.append({"key": key, "label": label, "button": button, "page": None, "index": index})

        tk.Label(
            nav.inner,
            text="提示：列表内右键可定位\n文件目录或打开程序",
            bg=C.NAV,
            fg=C.TEXT_MUTED,
            font=theme.font(8),
            justify="left",
            bd=0,
        ).pack(side="bottom", anchor="w", padx=theme.px(14), pady=theme.px(14))

    def _build_content(self):
        content = GlassFrame(self.scene, fill=C.CARD, scene=self.scene, shadow=True)
        top, bottom = self._body_box()
        content.place(
            x=self._margin + self._nav_w + self._gap,
            y=top,
            relwidth=1,
            width=-(self._margin + self._nav_w + self._gap + self._margin),
            relheight=1,
            height=-(top + bottom),
        )
        self.content = content
        self.page_host = tk.Frame(content.inner, bg=C.CARD)
        self.page_host.place(x=0, y=0, relwidth=1, relheight=1)

        factories = {
            "memory": MemoryTab,
            "disk": DiskTab,
            "process": ProcessTab,
            "uninstall": UninstallTab,
                "startup": StartupTab,
            "widgets": WidgetsTab,
        }
        for entry in self._pages:
            page = factories[entry["key"]](self.page_host, self)
            page.place(x=0, y=0, relwidth=1, relheight=1)
            entry["page"] = page

        # 兼容旧引用命名
        self.tab_memory = self._page("memory")
        self.tab_disk = self._page("disk")
        self.tab_process = self._page("process")
        self.tab_uninstall = self._page("uninstall")
        self.tab_startup = self._page("startup")

    def _build_status_bar(self):
        bar = GlassFrame(self.scene, fill=C.STATUS, scene=self.scene, shadow=False)
        bar.place(
            x=self._margin,
            relx=0,
            rely=1.0,
            y=-self._margin,
            anchor="sw",
            relwidth=1,
            width=-2 * self._margin,
            height=self._status_h,
        )
        self.status_bar = bar

        self.status = tk.StringVar(value="就绪")
        tk.Label(
            bar.inner,
            textvariable=self.status,
            bg=C.STATUS,
            fg=C.TEXT,
            font=theme.font(9),
            bd=0,
        ).place(x=theme.px(16), rely=0.5, anchor="w")

        tk.Label(
            bar.inner,
            text="按 F5 刷新当前页 · 快捷键 Alt+1~6 切换功能",
            bg=C.STATUS,
            fg=C.TEXT_MUTED,
            font=theme.font(9),
            bd=0,
        ).place(relx=1.0, x=-theme.px(16), rely=0.5, anchor="e")

    # ------------------------------------------------------------ 导航
    def _page(self, key):
        for entry in self._pages:
            if entry["key"] == key:
                return entry["page"]
        return None

    def select(self, key):
        target = None
        for entry in self._pages:
            active = entry["key"] == key
            entry["button"].set_active(active)
            if active:
                target = entry
        if target is None:
            return
        page = target["page"]
        page.place(x=0, y=0, relwidth=1, relheight=1)
        page.lift()
        self._current = key
        self.set_status("当前功能：%s" % target["label"])
        if hasattr(page, "on_show"):
            try:
                page.on_show()
            except Exception as exc:  # noqa: BLE001
                self.set_status("加载失败：%s" % exc)

    def _bind_shortcuts(self):
        self.root.bind("<F5>", lambda _event: self.refresh_current_tab())
        for entry in self._pages:
            self.root.bind(
                "<Alt-Key-%d>" % entry["index"],
                lambda _event, k=entry["key"]: self.select(k),
            )
        self.root.bind("<Escape>", lambda _event: self.set_status("就绪"))

    # ------------------------------------------------------------ 行为
    def set_status(self, message: str):
        if hasattr(self, "status"):
            self.status.set(message)

    def current_page(self):
        return self._page(self._current) if self._current else None

    def refresh_current_tab(self):
        page = self.current_page()
        if page is not None and hasattr(page, "refresh"):
            page.refresh()
        elif page is not None:
            self.set_status("当前页面暂不支持刷新")

    # ------------------------------------------------------------ 更新
    def open_update_dialog(self):
        """打开检查更新窗口；已经开着就提到最前面。"""
        dialog = getattr(self, "_update_dialog", None)
        if dialog is not None:
            try:
                if dialog.winfo_exists():
                    dialog.deiconify()
                    dialog.lift()
                    dialog.focus_force()
                    return
            except tk.TclError:
                pass
            self._update_dialog = None
        from gui.update_dialog import UpdateDialog

        self._update_dialog = UpdateDialog(self.root, on_quit=self.quit_app)

    def _auto_update_check(self):
        """启动后查一次；之后按 updater.TICK_SECONDS 周期兜一圈，真正查不查由间隔决定。"""
        from modules import updater

        try:
            allowed, _reason = updater.should_auto_check()
        except Exception:  # noqa: BLE001
            allowed = False
        if allowed:
            threading.Thread(target=self._auto_update_worker, daemon=True).start()
        # 常驻托盘也要定时看，不然只有开程序那天会查一次
        try:
            self.root.after(max(60, updater.TICK_SECONDS) * 1000, self._auto_update_check)
        except tk.TclError:
            pass

    def _auto_update_worker(self):
        from modules import updater

        try:
            info = updater.check()
            updater.mark_checked()
        except Exception as exc:  # noqa: BLE001
            info = {"ok": False, "error": str(exc)}
        try:
            self.root.after(0, lambda: self._on_auto_update(info))
        except tk.TclError:
            pass

    def _on_auto_update(self, info):
        from modules import updater

        if not isinstance(info, dict) or not updater.needs_attention(info):
            return
        version = str(info.get("version") or "")
        try:
            self.update_button.set_text("有新版本 %s" % version)
            self.update_button.set_accent(True)
        except (AttributeError, tk.TclError):
            pass
        self.set_status("发现新版本 %s，点右上角按钮可下载安装" % version)
        if self._tray is not None:
            try:
                self._tray.notify("WinToolbox 有新版本 %s" % version)
            except Exception:  # noqa: BLE001
                pass

    def _restart_admin(self):
        from tkinter import messagebox

        if not messagebox.askyesno(
            "以管理员身份重启",
            "将以管理员权限重新启动本程序，当前窗口会关闭。是否继续？",
            parent=self.root,
        ):
            return
        if not common.restart_as_admin():
            # UAC 被取消或新实例启动失败：保留当前实例，不能把程序关掉
            messagebox.showerror(
                "提升权限失败",
                "未能以管理员身份启动新实例（可能取消了 UAC 提示）。\n"
                "当前程序继续以普通权限运行。",
                parent=self.root,
            )
            return
        # 新实例已拉起：本实例交出单例锁并完整退出（停托盘 + 关窗口），
        # 由提权实例接管，避免两个实例 / 两个托盘图标并存
        self.shutdown()
