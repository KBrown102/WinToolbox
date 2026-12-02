# -*- coding: utf-8 -*-
"""WinToolbox 的 WebView2 外壳：组件中心与六个功能页都在这里。

    python webui/app.py       只调试外壳
    python main.py            正式入口（单实例、自动启动、右键粉碎都在那边）

界面改动只动 webui/assets；数据一律走 modules/* 的公共接口。
"""

import ctypes
import functools
import http.server
import json
import os
import socket
import socketserver
import sys
import threading
import time
from ctypes import wintypes

WEBUI_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(WEBUI_DIR)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import webview  # noqa: E402
from PIL import Image  # noqa: E402

from modules import (  # noqa: E402
    app_uninstaller, appinfo, autostart, common, disk_cleaner, icon_extract,
    memory_cleaner, net_accel, plugins_host, process_manager, settings,
    startup_manager, updater,
)


def _runtime_dir():
    """背景缓存、端口号、调试输出都写这里：装进 Program Files 也写得进。"""
    base = getattr(settings, "CONFIG_DIR", "") or os.path.join(
        os.environ.get("APPDATA", os.path.expanduser("~")), "WildCodeToolbox")
    path = os.path.join(base, "shell")
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, "_w.tmp")
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write("1")
        os.remove(probe)
        return path
    except OSError:
        pass
    fallback = os.path.join(os.environ.get("TEMP", base), "WinToolboxShell")
    try:
        os.makedirs(fallback, exist_ok=True)
    except OSError:
        pass
    return fallback


RUNTIME_DIR = _runtime_dir()
BG_FILE = os.path.join(RUNTIME_DIR, "_bg.jpg")
BG_STAMP = os.path.join(RUNTIME_DIR, "_bg.stamp")

MODE_LABELS = {"direct": "直连 IP", "relay": "分片转发", "ca": "证书模式"}
WINDOW_TITLE = "系统优化工具"

u32 = ctypes.WinDLL("user32", use_last_error=True)


# ------------------------------------------------------------------ 背景图
def ensure_background():
    """按配置里那张图生成 _bg.jpg；图片或进程变化才重出，避免每次启动都转码。"""
    app_conf = settings.load_config().get("app") or {}
    source = (app_conf.get("bgImage") or "").strip()
    if not source or not os.path.isfile(source):
        if os.path.isfile(BG_FILE):
            try:
                os.remove(BG_FILE)
            except OSError:
                pass
        return False
    try:
        stamp = "%s|%d" % (os.path.abspath(source), int(os.path.getmtime(source)))
        cached = ""
        if os.path.isfile(BG_STAMP):
            with open(BG_STAMP, "r", encoding="utf-8") as handle:
                cached = handle.read().strip()
        if cached == stamp and os.path.isfile(BG_FILE):
            return True
        image = Image.open(source).convert("RGB")
        image.thumbnail((1920, 1920), Image.LANCZOS)
        image.save(BG_FILE, "JPEG", quality=84)
        with open(BG_STAMP, "w", encoding="utf-8") as handle:
            handle.write(stamp)
        return True
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ 状态文案
def status_text(plugin, section):
    """卡片状态行。规则照 Tk 版 tab_widgets._status_text_for，抽成纯文本。"""
    enabled = bool(section.get("enabled", False))
    if not enabled:
        return "已停用（开关已关闭）"
    kind = plugin.get("statusKind") or "generic"
    if kind == "space":
        return "运行中 · 阈值 %s GB / 每 %s 分钟检查" % (
            section.get("thresholdGB", 15), section.get("intervalMinutes", 30))
    if kind == "shelf":
        roots = section.get("roots") or []
        if not roots:
            return "未配置扫描路径 —— 点卡片进配置加路径"
        return "运行中 · 配置 %d 个扫描目录" % len(roots)
    if kind == "accel":
        key = plugin.get("managerKey") or plugin.get("id") or ""
        mode = MODE_LABELS.get(str(section.get("mode", "direct")), "直连 IP")
        try:
            entries = net_accel.accel_status(key)
        except Exception:  # noqa: BLE001
            entries = []
        if entries:
            return "%s · 已加速 %d 个域名 · 每 %s 分钟重测" % (
                mode, len(entries), section.get("refreshMinutes", 10))
        return "%s · 校验中…" % mode
    return "已启用"


def snapshot():
    """一次给前端的花括号：插件列表 + 每段的开关状态 + 状态文案 + 计数。"""
    config = settings.load_config()
    plugins = plugins_host.describe()
    cards = []
    enabled_count = 0
    for plugin in plugins:
        section = config.get(plugin["section"]) or {}
        enabled = bool(section.get("enabled", False))
        enabled_count += 1 if enabled else 0
        cards.append({
            "id": plugin["id"],
            "name": plugin["name"],
            "icon": plugin["icon"] or "▣",
            "category": plugin["category"],
            "summary": plugin["summary"] or "（没有声明简介）",
            "detail": plugin["detail"],
            "enabled": enabled,
            "status": status_text(plugin, section),
        })
    app_conf = config.get("app") or {}
    try:
        is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        is_admin = False
    return {
        "cards": cards,
        "count": "%d / %d 已启用" % (enabled_count, len(cards)),
        "isAdmin": is_admin,
        "version": appinfo.APP_VERSION,
        "theme": app_conf.get("theme") or "pine",
        "accent": app_conf.get("accent") or "",
        "bgDim": app_conf.get("bgDim", 30),
        "hasBg": os.path.isfile(BG_FILE),
        "errors": ["%s：%s" % (pid, msg) for pid, msg in plugins_host.errors()],
    }


# ------------------------------------------------------------------ JS API
class Api(object):
    def __init__(self):
        self.window = None
        self._maximized = False
        self._restore = None
        # 列表页的缓存：前端用下标操作行，这里记住上次列出来的对象
        self._apps = []
        self._startup = []
        self._update_info = None
        self._dl = {"busy": False, "percent": 0, "done": 0, "total": 0,
                    "rate": 0, "path": "", "error": "", "started": 0.0}
        self._dl_lock = threading.Lock()

    # ---- 数据
    def bootstrap(self):
        return snapshot()

    def toggle(self, plugin_id, value):
        config = settings.load_config()
        plugin = plugins_host.get(plugin_id)
        if plugin is None:
            return {"ok": False, "message": "没有这个组件：%s" % plugin_id}
        section = config.get(plugin.section)
        if section is None:
            return {"ok": False, "message": "配置里没有 %s 这一段" % plugin.section}
        section["enabled"] = bool(value)
        if not settings.save_config(config):
            return {"ok": False, "message": "无法写入配置文件"}
        data = snapshot()
        card = next((c for c in data["cards"] if c["id"] == plugin_id), None)
        return {"ok": True, "card": card, "count": data["count"],
                "message": "%s 已%s" % (plugin.name, "启用" if value else "停用")}

    def refresh(self):
        return snapshot()

    # ---- 内存
    def memory_status(self):
        info = memory_cleaner.get_memory_info()
        details = memory_cleaner.get_memory_details()
        tops = memory_cleaner.get_top_processes(8)
        for row in tops:
            exe = icon_extract.exe_from_pid(row["pid"])
            row["exe"] = exe or ""
        return {
            "total": info["total"],
            "used": info["used"],
            "available": info["available"],
            "percent": info["percent"],
            "commitUsed": info["page_total"] - info["page_available"],
            "commitTotal": info["page_total"],
            "standby": details.get("standby") if details.get("ok") else None,
            "free": details.get("free_zero") if details.get("ok") else None,
            "detailsOk": bool(details.get("ok")),
            "tops": [{"name": r["name"], "pid": r["pid"], "memory": r["memory"],
                      "exe": r.get("exe", "")} for r in tops],
        }

    def memory_clean(self):
        result = memory_cleaner.empty_working_sets()
        flushed = memory_cleaner.flush_system_cache()
        return {
            "success": result.get("success", 0),
            "failed": result.get("failed", 0),
            "trimmed": result.get("trimmed", 0),
            "freed": result.get("freed", 0),
            "cacheFlushed": bool(flushed),
        }

    def memory_purge(self):
        before = memory_cleaner.get_memory_details()
        result = memory_cleaner.purge_standby()
        after = memory_cleaner.get_memory_details()
        return {
            "ok": bool(result.get("ok")),
            "error": result.get("error", ""),
            "before": {"standby": before.get("standby"), "free": before.get("free_zero")}
            if before.get("ok") else None,
            "after": {"standby": after.get("standby"), "free": after.get("free_zero")}
            if after.get("ok") else None,
        }

    def memory_flush(self):
        return bool(memory_cleaner.flush_system_cache())

    # ---- 垃圾清理
    def disk_targets(self):
        return [{"name": t["name"], "path": t["path"], "desc": t["desc"],
                 "needAdmin": bool(t.get("need_admin")),
                 "exists": os.path.isdir(t["path"])}
                for t in disk_cleaner.get_targets()]

    def disk_scan(self):
        rows = []
        for target in disk_cleaner.get_targets():
            stats = disk_cleaner.scan_target(target["path"])
            rows.append({"path": target["path"], "name": target["name"],
                         "size": stats["size"], "files": stats["files"]})
        return rows

    def disk_clean(self, paths):
        targets = [t for t in disk_cleaner.get_targets() if t["path"] in set(paths or [])]
        if not targets:
            return {"error": "没有选中可清理的位置"}
        summary = disk_cleaner.clean_targets(targets)
        return {
            "deleted": summary["deleted"],
            "failed": summary["failed"],
            "freed": summary["freed"],
            "results": [{"name": r["name"], "deleted": r["deleted"],
                         "failed": r["failed"], "freed": r["freed"],
                         "errors": r["errors"][:5]} for r in summary["results"]],
        }

    def open_path(self, path):
        common.open_path(path)
        return True

    def open_folder(self, path):
        return common.open_containing_folder(path)

    # ---- 进程管理
    def process_list(self):
        rows = process_manager.list_processes(with_cpu=False)
        try:
            process_manager.sample_cpu(rows)
        except Exception:  # noqa: BLE001
            pass
        return [{
            "pid": row["pid"],
            "name": row["name"],
            "cpu": round(float(row.get("cpu") or 0.0), 1),
            "memory": row.get("memory") or 0,
            "status": row.get("status") or "",
            "user": row.get("user") or "",
            "exe": row.get("exe") or "",
            "protected": bool(row.get("protected")),
        } for row in rows]

    def process_detail(self, pid):
        detail = process_manager.get_process_detail(int(pid))
        created = detail.get("create_time")
        if created:
            detail["create_text"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(created))
        else:
            detail["create_text"] = ""
        return detail

    def process_kill(self, pid, force=False):
        return process_manager.kill_process(int(pid), force=bool(force))

    def process_suspend(self, pid):
        return process_manager.suspend_process(int(pid))

    def process_resume(self, pid):
        return process_manager.resume_process(int(pid))

    # ---- 应用卸载
    def apps_list(self):
        apps = app_uninstaller.list_installed_apps()
        self._apps = apps
        return [{
            "name": app.get("name") or "",
            "version": app.get("version") or "",
            "publisher": app.get("publisher") or "",
            "installDate": app.get("install_date") or "",
            "sizeKb": app.get("size_kb") or 0,
            "location": (app.get("install_location") or "").strip().strip('"'),
            "keyPath": app.get("key_path") or "",
            "uninstallString": app.get("uninstall_string") or "",
        } for app in apps]

    def app_action(self, index, action, silent=False):
        try:
            app = self._apps[int(index)]
        except (IndexError, ValueError):
            return {"ok": False, "reason": "程序列表已变化，请刷新后重试"}
        if action == "open":
            result = app_uninstaller.open_install_location(app)
            return {"ok": bool(result.get("ok")), "reason": result.get("reason", "")}
        result = app_uninstaller.uninstall_app(app, silent=bool(silent))
        return {"ok": bool(result.get("ok")), "reason": result.get("reason", ""),
                "command": result.get("command", "")}

    def app_command(self, index, silent=False):
        try:
            app = self._apps[int(index)]
        except (IndexError, ValueError):
            return ""
        try:
            return app_uninstaller.build_uninstall_command(app, silent=bool(silent))
        except Exception:  # noqa: BLE001
            return app.get("uninstall_string") or ""

    # ---- 启动项
    def startup_list(self):
        items = startup_manager.list_items()
        self._startup = items
        return [{
            "name": item.get("name") or "",
            "command": item.get("command") or "",
            "label": item.get("label") or "",
            "enabled": bool(item.get("enabled")),
        } for item in items]

    def startup_action(self, index, action):
        try:
            item = self._startup[int(index)]
        except (IndexError, ValueError):
            return {"ok": False, "reason": "启动项列表已变化，请刷新后重试"}
        if action == "enable":
            result = startup_manager.enable_item(item)
        elif action == "disable":
            result = startup_manager.disable_item(item)
        else:
            result = startup_manager.delete_item(item)
        return {"ok": bool(result.get("ok")), "reason": result.get("reason", "")}

    def startup_add(self, name, command, hive="HKCU"):
        result = startup_manager.add_item(str(name or ""), str(command or ""), str(hive or "HKCU"))
        return {"ok": bool(result.get("ok")), "reason": result.get("reason", "")}

    def pick_file(self):
        """选一个可执行文件（添加启动项时用）。"""
        try:
            picked = self.window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=False,
                file_types=("程序 (*.exe)", "所有文件 (*.*)"))
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "path": "", "reason": "%s: %s" % (type(exc).__name__, exc)}
        path = picked[0] if picked else ""
        return {"ok": True, "path": path}

    # ---- 设置
    def settings_get(self):
        config = settings.load_config()
        app_conf = config.get("app") or {}
        update_conf = config.get("update") or {}
        try:
            autostart_on = bool(autostart.is_enabled())
        except Exception:  # noqa: BLE001
            autostart_on = False
        return {
            "version": appinfo.APP_VERSION,
            "portable": not updater.installed_by_setup(),
            "theme": app_conf.get("theme") or "pine",
            "accent": app_conf.get("accent") or "",
            "bgImage": app_conf.get("bgImage") or "",
            "bgDim": int(app_conf.get("bgDim", 30) or 0),
            "closeAction": app_conf.get("closeAction") or "tray",
            "hideHint": bool(app_conf.get("hideHint", True)),
            "trayMetrics": bool(app_conf.get("trayMetrics", True)),
            "cacheDir": settings.cache_dir(),
            "configDir": settings.CONFIG_DIR,
            "updateAuto": bool(update_conf.get("auto", True)),
            "updateInterval": int(update_conf.get("interval_hours") or 24),
            "updateSkipped": update_conf.get("skipped") or "",
            "updateRepo": updater.repo_name() or "",
            "updateLast": updater.last_check_text(),
            "autostart": autostart_on,
        }

    def settings_set(self, key, value):
        allowed = {"theme", "accent", "bgImage", "bgDim", "closeAction",
                   "hideHint", "trayMetrics", "cacheDir",
                   "updateAuto", "updateInterval"}
        if key not in allowed:
            return {"ok": False, "reason": "不认识的设置项：%s" % key}
        if key == "bgDim":
            try:
                value = max(0, min(100, int(value)))
            except (TypeError, ValueError):
                return {"ok": False, "reason": "暗度要是 0-100 的整数"}
        if key == "updateAuto":
            updater.toggled_auto(bool(value))
            return {"ok": True, "reason": ""}
        if key == "updateInterval":
            if not updater.set_interval(value):
                return {"ok": False, "reason": "间隔填 1~720 之间的整数小时"}
            return {"ok": True, "reason": ""}
        ok = settings.save_app(**{key: value})
        if key == "bgImage":
            ensure_background()
        return {"ok": bool(ok), "reason": "" if ok else "无法写入配置文件"}

    def bg_pick(self):
        """弹系统文件选择框挑背景图，返回新路径（取消返回空串）。"""
        try:
            picked = self.window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=False,
                file_types=("图片 (*.jpg;*.jpeg;*.png;*.webp;*.gif)", "所有文件 (*.*)"))
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "path": "", "reason": "%s: %s" % (type(exc).__name__, exc)}
        path = picked[0] if picked else ""
        if not path:
            return {"ok": True, "path": ""}
        if not settings.save_app(bgImage=path):
            return {"ok": False, "path": "", "reason": "配置写不进去"}
        ensure_background()
        return {"ok": True, "path": path}

    def bg_clear(self):
        settings.save_app(bgImage="")
        ensure_background()
        return {"ok": True}

    def pick_dir(self):
        """选缓存目录。"""
        try:
            picked = self.window.create_file_dialog(webview.FOLDER_DIALOG)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "path": "", "reason": "%s: %s" % (type(exc).__name__, exc)}
        path = picked[0] if picked else ""
        if not path:
            return {"ok": True, "path": ""}
        if not settings.save_app(cacheDir=os.path.abspath(path)):
            return {"ok": False, "path": "", "reason": "配置写不进去"}
        return {"ok": True, "path": settings.cache_dir()}

    def autostart_set(self, enabled):
        try:
            ok = autostart.set_enabled(bool(enabled))
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "reason": str(exc)}
        return {"ok": bool(ok), "enabled": bool(autostart.is_enabled()),
                "reason": "" if ok else "注册表 Run 项不可写（可能需要管理员）"}

    def cache_dir_open(self):
        path = settings.cache_dir()
        os.startfile(path)  # noqa: S606 - 用户自己指定的目录
        return path

    def open_url(self, url):
        import webbrowser
        webbrowser.open(str(url))
        return True

    def restart_app(self):
        import subprocess
        if getattr(sys, "frozen", False):
            # 打包后由 exe 自己重启自己（main.py 的默认路径就是这套外壳）
            cmd = [sys.executable]
            cwd = os.path.dirname(os.path.abspath(sys.executable))
        else:
            cmd = [sys.executable, os.path.join(WEBUI_DIR, "app.py")]
            cwd = BASE_DIR
        threading.Timer(1.0, lambda: subprocess.Popen(
            cmd, cwd=cwd, creationflags=0x00000008)).start()
        hwnd = u32.FindWindowW(None, WINDOW_TITLE) or 0
        if hwnd:
            threading.Timer(1.4, lambda: u32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)).start()
        return True

    # ---- 更新
    def update_state(self):
        info = self._update_info or {}
        return {
            "auto": bool(updater.state().get("auto", True)),
            "headline": info.get("headline", "还没检查"),
            "detail": info.get("detail", ""),
            "notes": info.get("notes", ""),
            "hasUpdate": bool(info.get("has_update")),
            "version": info.get("version", ""),
            "skippable": bool(info.get("has_update")),
            "downloadable": bool(info.get("has_update") and info.get("asset")),
            "last": updater.last_check_text(),
        }

    def update_check(self):
        repo = updater.repo_name()
        info = updater.check(repo) if repo else {"ok": False, "error": "内置更新源是空的"}
        try:
            updater.mark_checked()
        except Exception:  # noqa: BLE001
            pass
        if not info.get("ok"):
            self._update_info = {"headline": "检查失败", "detail": str(info.get("error") or "未知错误"),
                                 "notes": "", "has_update": False}
            return self.update_state()
        self._update_info = info
        asset = info.get("asset") or {}
        if info.get("has_update"):
            size_mb = float(asset.get("size") or 0) / (1024 * 1024)
            headline = "发现新版本 %s（当前 %s）" % (info.get("version"), appinfo.APP_VERSION)
            detail = "安装包 %s · %.1f MB · 发布于 %s" % (
                asset.get("name") or "-", size_mb, (info.get("published_at") or "")[:10])
        else:
            headline = "已是最新版本（%s）" % appinfo.APP_VERSION
            detail = "GitHub 上最新的 release 是 %s" % (info.get("version") or "-")
        self._update_info["headline"] = headline
        self._update_info["detail"] = detail
        self._update_info["notes"] = info.get("notes") or "（这个版本没有写发布说明）"
        return self.update_state()

    def update_skip(self, version):
        updater.skip_version(str(version or ""))
        return self.update_state()

    def update_download(self):
        if self._dl.get("busy"):
            return {"ok": False, "reason": "已经在下载了"}
        asset = (self._update_info or {}).get("asset") or {}
        if not asset:
            return {"ok": False, "reason": "没有可下载的安装包"}
        with self._dl_lock:
            self._dl = {"busy": True, "percent": 0, "done": 0,
                        "total": float(asset.get("size") or 0), "rate": 0,
                        "path": "", "error": "", "started": time.time()}

        def on_progress(done, total):
            with self._dl_lock:
                elapsed = max(0.1, time.time() - self._dl["started"])
                self._dl["done"] = done
                self._dl["total"] = total or done
                self._dl["percent"] = int(done * 100 / total) if total else 0
                self._dl["rate"] = done / elapsed / 1024

        def work():
            ok, path, error = updater.download(asset, progress=on_progress)
            with self._dl_lock:
                self._dl["busy"] = False
                self._dl["path"] = path if ok else ""
                self._dl["error"] = "" if ok else str(error)

        threading.Thread(target=work, daemon=True).start()
        return {"ok": True}

    def update_progress(self):
        with self._dl_lock:
            return dict(self._dl)

    def update_install(self):
        with self._dl_lock:
            path = self._dl.get("path") or ""
        if not path or not os.path.isfile(path):
            return {"ok": False, "reason": "安装包还没下载好"}
        started, message = updater.install(path)
        if not started:
            return {"ok": False, "reason": message}
        hwnd = u32.FindWindowW(None, WINDOW_TITLE) or 0
        if hwnd:
            threading.Timer(0.6, lambda: u32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)).start()
        return {"ok": True, "reason": ""}

    # ---- 窗口
    def start_drag(self):
        """兼容旧调用：拖动由 TitleDrag 原生线程接管，页面不需要参与。"""
        return True

    def _hwnd(self):
        return u32.FindWindowW(None, WINDOW_TITLE) or 0

    # ---- 调试
    def log(self, text):
        self._log("js: %s" % text)
        return True

    def _log(self, text):
        try:
            path = os.path.join(RUNTIME_DIR, "_drag.log")
            with open(path, "a", encoding="utf-8") as handle:
                handle.write("%.2f %s\n" % (time.time(), text))
        except OSError:
            pass

    def minimize(self):
        """最小化走 WM_SYSCOMMAND/SC_MINIMIZE。

        frameless 窗没有 WS_MINIMIZEBOX，ShowWindow(SW_MINIMIZE) 会被系统忽略；
        PostMessage 这条能过，任务栏点图标可恢复。
        """
        hwnd = self._hwnd()
        if not hwnd:
            return False
        return bool(u32.PostMessageW(wintypes.HWND(hwnd), 0x0112, 0xF020, 0))

    def close(self):
        """关闭按钮：按设置里的 closeAction 决定收托盘还是真退出。

        收托盘走 Win32 ShowWindow(SW_HIDE)，不碰 pywebview 对象，所以可以在
        HTTP 线程里调；恢复靠托盘菜单的「显示」。返回实际动作，前端据此提示。
        """
        try:
            action = (settings.load_config().get("app") or {}).get("closeAction") or "tray"
        except Exception:  # noqa: BLE001
            action = "tray"
        if action != "quit" and not _TRAY_OK:
            # 托盘没起来时把窗口藏了就再也找不回来，这种情况直接退
            action = "quit"
        hwnd = self._hwnd()
        if not hwnd:
            return False
        handle = wintypes.HWND(hwnd)
        if action == "quit":
            # 只发 WM_CLOSE 时 pywebview 有时关掉窗口却不返回 start()，进程留在后台
            # （4 个线程、0 CPU、hwnd 已 0）。1 秒后兜底硬退，托盘图标由 explorer 回收。
            def _quit():
                try:
                    u32.PostMessageW(handle, 0x0010, 0, 0)
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(1.0)
                os._exit(0)

            threading.Timer(0.2, _quit).start()
            return "quit"
        threading.Timer(0.2, lambda: u32.ShowWindow(handle, 0)).start()
        return "tray"

    def toggle_max(self):
        """最大化 / 还原：铺到工作区，不用 SW_MAXIMIZE。

        frameless 的 WinForms 窗用 SW_MAXIMIZE 会连任务栏一起盖住，
        这里自己算工作区矩形（SPI_GETWORKAREA），并记住还原前的尺寸。
        """
        hwnd = self._hwnd()
        if not hwnd:
            return False
        try:
            handle = wintypes.HWND(hwnd)
            if self._maximized and self._restore:
                left, top, width, height = self._restore
                u32.SetWindowPos(handle, wintypes.HWND(0), left, top, width, height, 0x0004)
                self._maximized = False
                return True
            rect = wintypes.RECT()
            if not u32.GetWindowRect(handle, ctypes.byref(rect)):
                return False
            self._restore = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
            area = wintypes.RECT()
            u32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)   # SPI_GETWORKAREA
            if area.right - area.left <= 0:
                return False
            u32.SetWindowPos(handle, wintypes.HWND(0), area.left, area.top,
                             area.right - area.left, area.bottom - area.top, 0x0004)
            self._maximized = True
            return True
        except Exception:  # noqa: BLE001
            return False


# ------------------------------------------------------------------ 标题栏拖动
class TitleDrag(object):
    """原生标题栏拖动：轮询物理左键，按下点在窗口顶栏就搬窗口。

    frameless 窗口丢了 WS_CAPTION，页面里的 -webkit-app-region:drag 和
    WM_NCLBUTTONDOWN 都不启动系统移动；这里绕开页面事件，直接看鼠标按键，
    位移超过阈值才搬窗口，所以点按钮不会连带拖动。
    """

    def __init__(self, slot=76):
        self.slot = slot
        self._stop = False
        self._was_iconic = False

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop = True

    def _watch_iconic(self):
        """从最小化恢复时逼 WebView2 重绘。

        WebView2 恢复后只剩窗口底色、页面整块不画（实测），
        把宽度顶 1px 再撤回，Form 收到 resize 就会重绘。
        """
        hwnd = u32.FindWindowW(None, WINDOW_TITLE) or 0
        if not hwnd:
            return
        iconic = bool(u32.IsIconic(wintypes.HWND(hwnd)))
        if self._was_iconic and not iconic:
            rect = wintypes.RECT()
            u32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
            width = rect.right - rect.left
            height = rect.bottom - rect.top
            if width > 100 and rect.left > -1000:
                handle = wintypes.HWND(hwnd)
                u32.SetWindowPos(handle, wintypes.HWND(0), rect.left, rect.top,
                                 width + 1, height, 0x0004)
                time.sleep(0.08)
                u32.SetWindowPos(handle, wintypes.HWND(0), rect.left, rect.top,
                                 width, height, 0x0004)
        self._was_iconic = iconic

    def _run(self):
        point = wintypes.POINT()
        rect = wintypes.RECT()
        holding = False
        hwnd = 0
        press = (0, 0)
        origin = (0, 0)
        tick = 0
        while not self._stop:
            time.sleep(0.014)
            tick += 1
            if not (u32.GetAsyncKeyState(0x01) & 0x8000):
                holding = False
                if tick % 20 == 0:
                    self._watch_iconic()
                continue
            if not u32.GetCursorPos(ctypes.byref(point)):
                continue
            if not holding:
                hwnd = u32.FindWindowW(None, WINDOW_TITLE) or 0
                if not hwnd:
                    continue
                # 鼠标压在别的窗口上时，那条带子也可能落在我们头顶，
                # 所以只认"窗口自己是前台"的那一下
                if u32.GetForegroundWindow() != hwnd:
                    continue
                u32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
                # 最小化时窗口被塞到 -32000，最大化时铺满工作区，这两种都不拖
                if rect.left < -1000:
                    continue
                area = wintypes.RECT()
                u32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)
                if rect.right - rect.left >= area.right - area.left - 4:
                    continue
                if (rect.left <= point.x < rect.right
                        and rect.top <= point.y < rect.top + self.slot):
                    holding = True
                    press = (point.x, point.y)
                    origin = (rect.left, rect.top)
                continue
            dx = point.x - press[0]
            dy = point.y - press[1]
            if abs(dx) + abs(dy) > 3:
                u32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(0),
                                 origin[0] + dx, origin[1] + dy, 0, 0, 0x0001 | 0x0004)


# ------------------------------------------------------------------ 静态服务
_API = None
RPC_METHODS = {
    "bootstrap", "refresh", "toggle", "minimize", "toggle_max", "close", "log",
    "memory_status", "memory_clean", "memory_purge", "memory_flush",
    "disk_targets", "disk_scan", "disk_clean",
    "open_path", "open_folder",
    "process_list", "process_detail", "process_kill", "process_suspend", "process_resume",
    "apps_list", "app_action", "app_command",
    "startup_list", "startup_action", "startup_add", "pick_file",
    "settings_get", "settings_set", "bg_pick", "bg_clear", "pick_dir",
    "autostart_set", "cache_dir_open", "open_url", "restart_app",
    "update_state", "update_check", "update_skip", "update_download",
    "update_progress", "update_install",
}


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    """本地只读静态服务 + /rpc/<方法> 的后门。

    不打印访问日志，禁缓存，重载改动立刻可见。前端直接 fetch 调这里，
    不依赖 WebView2 注入的 js_api（那个偶尔整段不注入，页面永远等不到）。
    """

    def log_message(self, fmt, *args):  # noqa: A003
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        # 背景图在配置目录里，不在静态目录里，单独接一下
        if self.path.split("?")[0].rstrip("/").endswith("_bg.jpg"):
            self._send_bg()
            return
        super().do_GET()

    def _send_bg(self):
        try:
            with open(BG_FILE, "rb") as handle:
                body = handle.read()
        except OSError:
            self.send_error(404)
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Last-Modified", self.date_time_string(
                os.path.getmtime(BG_FILE)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def do_POST(self):
        if not self.path.startswith("/rpc/"):
            self.send_error(404)
            return
        name = self.path[len("/rpc/"):]
        length = int(self.headers.get("Content-Length") or 0)
        try:
            args = json.loads((self.rfile.read(length) or b"[]").decode("utf-8") or "[]")
        except (ValueError, OSError):
            args = []
        if not isinstance(args, list):
            args = [args]
        if _API is None or name not in RPC_METHODS:
            payload = {"ok": False, "error": "没有这个方法：%s" % name}
        else:
            try:
                payload = {"ok": True, "data": getattr(_API, name)(*args)}
            except Exception as exc:  # noqa: BLE001
                payload = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass


def _port_free(port):
    """端口上已经有人应答就算被占，别赌 bind 会不会报错。"""
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.settimeout(0.25)
    try:
        return probe.connect_ex(("127.0.0.1", port)) != 0
    finally:
        probe.close()


def serve_webui():
    """把 webui 目录挂到 127.0.0.1，返回 base url。

    pywebview 自带的那套（传本地路径时它临时起服务）偶发资源取不到，
    页面 JS 整段不执行；自己起一个，进程活着服务就在。
    端口优先用 8765，占了就让系统挑，并把地址写进配置目录的 _port.txt 方便排查。
    """
    handler = functools.partial(_QuietHandler, directory=WEBUI_DIR)

    class _Bind(socketserver.ThreadingTCPServer):
        # Windows 的 SO_REUSEADDR 允许两个进程绑同一个端口，先绑的那个会一直
        # 收不到新连接（请求全超时）。NT 上关掉它，端口被占就老实报错。
        allow_reuse_address = os.name != "nt"
        daemon_threads = True

    httpd = None
    for port in (8765, 0):
        if port and not _port_free(port):
            continue
        try:
            httpd = _Bind(("127.0.0.1", port), handler)
            break
        except OSError:
            continue

    def _serve_loop():
        try:
            httpd.serve_forever(poll_interval=0.2)
        except BaseException:
            import traceback
            with open(os.path.join(RUNTIME_DIR, "_serve_err.txt"), "a",
                      encoding="utf-8") as handle:
                handle.write("----\n" + traceback.format_exc() + "\n")

    threading.Thread(target=_serve_loop, daemon=True).start()
    base = "http://127.0.0.1:%d" % httpd.server_address[1]
    try:
        with open(os.path.join(RUNTIME_DIR, "_port.txt"), "w", encoding="utf-8") as handle:
            handle.write(base)
    except OSError:
        pass
    return base


def _window_hwnd():
    try:
        return u32.FindWindowW(None, WINDOW_TITLE) or 0
    except Exception:  # noqa: BLE001
        return 0


_TRAY_OK = False


def start_tray():
    """托盘只留四个真用得上的动作：显示、隐藏、清内存、退出。

    pystray 缺了或者托盘起不了都不影响主程序；托盘线程直接调 Win32 与
    后台模块，不碰界面，所以不需要再切回主线程。
    """
    try:
        from modules.tray import TrayIcon
    except Exception:  # noqa: BLE001
        return None

    def show():
        hwnd = _window_hwnd()
        if not hwnd:
            return
        u32.ShowWindow(hwnd, 9 if u32.IsIconic(hwnd) else 5)
        u32.SetForegroundWindow(hwnd)

    def hide():
        hwnd = _window_hwnd()
        if hwnd:
            u32.ShowWindow(hwnd, 0)

    def quit_app():
        hwnd = _window_hwnd()
        if hwnd:
            u32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)

    def clean_memory():
        try:
            memory_cleaner.empty_working_sets()
            memory_cleaner.flush_system_cache()
        except Exception:  # noqa: BLE001
            pass

    def toggle_autostart():
        try:
            autostart.set_enabled(not autostart.is_enabled())
        except Exception:  # noqa: BLE001
            pass

    try:
        tray = TrayIcon(
            tooltip=WINDOW_TITLE,
            actions={"show": show, "hide": hide, "exit": quit_app,
                     "memory": clean_memory, "metrics": lambda: None,
                     "autostart": toggle_autostart},
            checkers={"autostart": autostart.is_enabled},
            dispatcher=lambda callback: callback(),
        )
        tray.start()
        global _TRAY_OK
        _TRAY_OK = bool(getattr(tray, "available", False)) and getattr(tray, "icon", None) is not None
        try:
            with open(os.path.join(RUNTIME_DIR, "_tray.txt"), "w", encoding="utf-8") as handle:
                handle.write("started=%s available=%s" % (tray.icon is not None, tray.available))
        except OSError:
            pass
        return tray
    except Exception:  # noqa: BLE001
        return None


def main():
    global _API
    if os.environ.get("WT_DUMP"):
        import faulthandler
        _dump = open(os.path.join(RUNTIME_DIR, "_dump.txt"), "w", encoding="utf-8")
        faulthandler.dump_traceback_later(8, repeat=True, file=_dump)
    ensure_background()
    api = Api()
    _API = api
    base = serve_webui()
    start_page = (os.environ.get("WT_PAGE") or "").strip()
    page_url = base + "/index.html" + ("?page=" + start_page if start_page else "")
    window = webview.create_window(
        "系统优化工具",
        url=page_url,
        width=1180,
        height=760,
        min_size=(960, 620),
        frameless=True,
        easy_drag=False,
        background_color="#0b0e11",
        text_select=False,
    )
    api.window = window
    drag = TitleDrag(slot=76)
    drag.start()
    tray = start_tray()

    def _diag():
        if os.environ.get("WT_TEST"):
            time.sleep(6)
            report = []
            try:
                report.append("start=" + str(window.evaluate_js(
                    "document.querySelector('.nav-item.on') ? "
                    "document.querySelector('.nav-item.on').dataset.page : 'none'")))
                window.evaluate_js("document.querySelector('.nav-item[data-page=\"disk\"]').click()")
                time.sleep(2.5)
                report.append(str(window.evaluate_js(
                    "JSON.stringify({diskHidden: document.querySelector('#page-disk').hidden,"
                    " rows: document.querySelectorAll('#disk-table tbody tr').length,"
                    " status: document.querySelector('#status-text').textContent})")))
                window.evaluate_js("document.querySelector('.nav-item[data-page=\"process\"]').click()")
                time.sleep(2.5)
                report.append(str(window.evaluate_js(
                    "JSON.stringify({procHidden: document.querySelector('#page-process').hidden,"
                    " rows: document.querySelectorAll('#proc-table tbody tr').length,"
                    " count: document.querySelector('#proc-count').textContent})")))
            except Exception as exc:  # noqa: BLE001
                report.append("ERR %r" % (exc,))
            with open(os.path.join(RUNTIME_DIR, "_navtest.txt"), "w", encoding="utf-8") as handle:
                handle.write("\n".join(report))
        if not os.environ.get("WT_DIAG"):
            return
        time.sleep(4)
        probe = """JSON.stringify((function(){
            var p = document.querySelector('#photo');
            var r = p ? p.getBoundingClientRect() : null;
            return {
                bg: p ? getComputedStyle(p).backgroundImage : 'no #photo',
                rect: r ? [r.left, r.top, r.width, r.height] : null,
                z: p ? getComputedStyle(p).zIndex : null,
                dim: getComputedStyle(document.documentElement).getPropertyValue('--dim'),
                cards: document.querySelectorAll('#cards .card').length,
                size: [innerWidth, innerHeight]
            };
        })())"""
        try:
            answer = window.evaluate_js(probe)
        except Exception as exc:  # noqa: BLE001
            answer = "ERR %r" % (exc,)
        with open(os.path.join(RUNTIME_DIR, "_dom.txt"), "w", encoding="utf-8") as handle:
            handle.write(str(answer))

    try:
        webview.start(func=_diag, gui="edgechromium")
    finally:
        if tray is not None:
            tray.stop()


if __name__ == "__main__":
    main()
