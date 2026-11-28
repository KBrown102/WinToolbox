# -*- coding: utf-8 -*-
"""通用工具函数。"""

import ctypes
import os
import subprocess
import sys


def is_admin() -> bool:
    """当前进程是否以管理员权限运行。"""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def format_bytes(num) -> str:
    """把字节数格式化成易读字符串。"""
    try:
        value = float(num)
    except (TypeError, ValueError):
        return "0 B"
    if value < 1024:
        return "%d B" % int(value)
    for unit in ("KB", "MB", "GB", "TB", "PB"):
        value /= 1024.0
        if value < 1024.0:
            return "%.1f %s" % (value, unit)
    return "%.1f EB" % value


def format_percent(value) -> str:
    try:
        return "%.1f%%" % float(value)
    except (TypeError, ValueError):
        return "-"


def safe_text(value) -> str:
    """把任意值安全转换为字符串。"""
    if value is None:
        return ""
    try:
        return str(value)
    except Exception:
        return ""


def open_in_explorer(path: str) -> None:
    """在资源管理器中打开目录或定位文件。"""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    if os.path.isdir(path):
        subprocess.Popen(["explorer", path])
    else:
        # explorer /select,<file> 可定位到文件
        subprocess.Popen(["explorer", "/select,", path])


def open_path(path: str) -> None:
    """用系统默认程序打开文件或目录。"""
    target = os.path.abspath(path)
    if not os.path.exists(target):
        raise FileNotFoundError(target)
    os.startfile(target)  # noqa: S606 - Windows 专用


def open_containing_folder(path: str) -> str:
    """打开目标所在目录：目录直接打开，文件则高亮定位；返回实际打开的路径。"""
    target = os.path.abspath(path)
    if os.path.isdir(target):
        subprocess.Popen(["explorer", target])
        return target
    if os.path.isfile(target):
        subprocess.Popen(["explorer", "/select,", target])
        return os.path.dirname(target)
    parent = os.path.dirname(target)
    while parent and not os.path.isdir(parent):
        parent = os.path.dirname(parent)
    if parent and os.path.isdir(parent):
        subprocess.Popen(["explorer", parent])
        return parent
    raise FileNotFoundError(target)


def restart_as_admin() -> bool:
    """以管理员身份重新启动自身（由 GUI 主动调用）。

    返回 True 表示提权后的新实例已被成功拉起；False 表示用户取消了 UAC
    提示或启动失败——此时调用方必须保留当前实例继续运行，不能直接退出。
    """
    try:
        shell32 = ctypes.windll.shell32
        shell32.ShellExecuteW.restype = ctypes.c_void_p
        shell32.ShellExecuteW.argtypes = (
            ctypes.c_void_p,  # hwnd
            ctypes.c_wchar_p,  # lpOperation
            ctypes.c_wchar_p,  # lpFile
            ctypes.c_wchar_p,  # lpParameters
            ctypes.c_wchar_p,  # lpDirectory
            ctypes.c_int,  # nShowCmd
        )
        if getattr(sys, "frozen", False):
            target = sys.executable
            params = " ".join('"%s"' % a for a in sys.argv[1:])
        else:
            target = sys.executable
            params = '"%s" %s' % (
                os.path.abspath(sys.argv[0]),
                " ".join('"%s"' % a for a in sys.argv[1:]),
            )
        result = shell32.ShellExecuteW(None, "runas", target, params.strip(), None, 1)
        # ShellExecuteW 返回值 <= 32 表示失败（5=拒绝访问，1223=用户在 UAC 中取消）
        return int(result or 0) > 32
    except Exception:
        return False
