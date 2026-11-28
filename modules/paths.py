# -*- coding: utf-8 -*-
"""路径与资源定位工具。

兼容两种运行形态：
    - 源码运行：项目根目录即本文件所在包的上级目录
    - PyInstaller 冻结运行：静态资源在解压目录 sys._MEIPASS 内，
      而崩溃日志等可写文件必须写到 exe 同级目录（_MEIPASS 是只读临时目录）
"""

import os
import sys


def is_frozen() -> bool:
    """是否运行在 PyInstaller 冻结环境中。"""
    return bool(getattr(sys, "frozen", False))


def project_dir() -> str:
    """项目根目录（源码运行）或 exe 所在目录（冻结运行）。"""
    if is_frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_path(*parts) -> str:
    """定位随程序分发的静态资源（图标等）。"""
    if is_frozen():
        base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def writable_path(*parts) -> str:
    """定位可写文件位置（exe 同级目录 / 项目根目录），必要时创建父目录。"""
    target = os.path.join(project_dir(), *parts)
    parent = os.path.dirname(target)
    if parent and not os.path.isdir(parent):
        try:
            os.makedirs(parent, exist_ok=True)
        except OSError:
            pass
    return target


APP_ICON_ICO = "assets/app.ico"
APP_ICON_PNG = "assets/app_256.png"
NAV_ICON_DIR = "assets/icons"
