# -*- coding: utf-8 -*-
"""Windows 系统优化工具箱 —— 程序入口。

运行方式:
    python main.py                 完整工具箱（多页 + 组件中心）
    python main.py --app shelf     只运行一个组件（独立窗口）
"""

import ctypes
import os
import sys
import tkinter as tk
import traceback
from tkinter import messagebox

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

# windowed 冻结模式下 sys.stdout / sys.stderr 为 None，
# 先做流守卫并把异常写入 exe 同目录日志，方便无控制台排查。
_CRASH_LOG = None


class _LazyLogStream:
    """延迟创建的日志流：只有真正写入时才生成日志文件，避免空日志。"""

    def __init__(self, path):
        self._path = path
        self._handle = None

    def _ensure(self):
        if self._handle is None:
            try:
                self._handle = open(self._path, "a", encoding="utf-8")
            except OSError:
                self._handle = False
        return self._handle

    def write(self, text):
        handle = self._ensure()
        if handle:
            try:
                handle.write(text)
                handle.flush()
            except OSError:
                pass
        return len(text)

    def flush(self):
        handle = self._ensure()
        if handle:
            try:
                handle.flush()
            except OSError:
                pass

    def isatty(self):
        return False


def _guard_streams():
    global _CRASH_LOG
    if not getattr(sys, "frozen", False):
        return
    _CRASH_LOG = os.path.join(
        os.path.dirname(os.path.abspath(sys.executable)), "wintoolbox.log"
    )
    stream = _LazyLogStream(_CRASH_LOG)
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def _write_crash(detail: str):
    if not _CRASH_LOG:
        return
    try:
        with open(_CRASH_LOG, "a", encoding="utf-8") as handle:
            handle.write(detail + "\n")
    except OSError:
        pass


def _enable_dpi_awareness():
    """让界面在高分屏下保持清晰（失败不影响运行）。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _notify_already_running(foreign: bool):
    """已有实例在运行时给出可见反馈，避免“双击没反应”。

    同权限实例会被命名事件直接唤起（不弹这个窗口）；只有跨权限
    （普通 vs 管理员）无法唤起时才需要提示，并 4 秒后自动关闭。
    """
    lines = ["WinToolbox 已在运行。"]
    if foreign:
        lines.append("已有一个以不同权限（可能是管理员）运行的实例。")
    lines.append("请从右下角托盘图标打开它（右键菜单：显示主窗口）。")
    try:
        root = tk.Tk()
        root.title("WinToolbox")
        root.resizable(False, False)
        try:
            root.attributes("-topmost", True)
        except tk.TclError:
            pass
        frame = tk.Frame(root, padx=26, pady=18)
        frame.pack()
        tk.Label(frame, text="\n".join(lines), justify="left", anchor="w").pack()
        root.update_idletasks()
        width = max(root.winfo_reqwidth(), 320)
        height = root.winfo_reqheight()
        root.geometry(
            "%dx%d+%d+%d"
            % (
                width,
                height,
                max(0, (root.winfo_screenwidth() - width) // 2),
                max(0, (root.winfo_screenheight() - height) // 3),
            )
        )
        root.after(4000, root.destroy)
        root.mainloop()
    except Exception:  # noqa: BLE001
        pass


def _parse_app_arg(argv):
    """解析 `--app <id>`；没有该参数返回 None。"""
    items = list(argv[1:])
    for index, item in enumerate(items):
        if item in ("--app", "-a"):
            if index + 1 < len(items):
                return items[index + 1]
            return ""
        if item.startswith("--app="):
            return item.split("=", 1)[1]
    return None


def _parse_shred_arg(argv):
    """解析 `--shred <路径...>`；没有该参数返回 None。

    资源管理器右键（verb 的 command 里写的是 `--shred "%1"`）走这条，
    没有路径时也认（等于空窗口，跟托盘菜单点开一样）。
    """
    items = list(argv[1:])
    for index, item in enumerate(items):
        if item == "--shred":
            return [part for part in items[index + 1:] if not part.startswith("--")]
        if item.startswith("--shred="):
            return [item.split("=", 1)[1]]
    return None


def _run():
    _enable_dpi_awareness()

    shred_paths = _parse_shred_arg(sys.argv)
    if shred_paths is not None:
        from gui import shred_window
        return shred_window.run([path.strip('"') for path in shred_paths])

    app_id = _parse_app_arg(sys.argv)
    if app_id is not None:
        # 单组件模式：一个进程只跑一个组件，自己一套单实例锁
        if not app_id.strip():
            root = tk.Tk()
            root.withdraw()
            messagebox.showwarning("缺少组件 id", "用法：WinToolbox.exe --app <组件 id>")
            root.destroy()
            return 2
        from gui.single_app import run as run_single
        return run_single(app_id.strip())

    # 进程单例锁：已有实例在运行时，唤起它并直接退出，不再开第二个窗口。
    # 8 秒等待窗口用于“以管理员身份重启”的交接期——旧实例正在退出、
    # 单例锁尚未释放，此时不能把自己的前任当成重复实例而退出。
    from modules.single_instance import SingleInstance

    instance = SingleInstance()
    if not instance.acquire(timeout=8.0):
        if not instance.notify_existing():
            _notify_already_running(instance.foreign)
        return 0

    try:
        from gui.main_window import MainWindow
    except Exception as exc:  # noqa: BLE001
        instance.release()
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "启动失败",
            "加载界面模块失败：\n%s\n\n请确认已安装依赖：pip install -r requirements.txt" % exc,
        )
        root.destroy()
        return 1

    try:
        from tkinterdnd2 import TkinterDnD
        root = TkinterDnD.Tk()
    except Exception:  # noqa: BLE001
        # tkinterdnd2 不可用时退回普通 Tk（文件拖拽功能不可用，其余功能正常）
        root = tk.Tk()
    window = MainWindow(root, instance)
    # 监听后续启动请求：把缩进托盘/最小化的主窗口重新显示出来
    instance.listen(root, window.show_window)
    root.mainloop()
    # 兜底：mainloop 被非 quit_app 路径结束（如外部 WM_QUIT）时，
    # 仍要移除通知区图标，否则会留下“死托盘”。
    try:
        window.close_tray()
    except Exception:  # noqa: BLE001
        pass
    instance.release()
    return 0


def main():
    _guard_streams()
    try:
        return _run()
    except Exception:  # noqa: BLE001
        detail = traceback.format_exc()
        _write_crash(detail)
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("程序异常", detail[-1500:])
            root.destroy()
        except Exception:  # noqa: BLE001
            pass
        return 1


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    sys.exit(main())
