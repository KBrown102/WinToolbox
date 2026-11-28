# -*- coding: utf-8 -*-
"""一键打包。

两种产物：
    --mode portable   dist\\WinToolbox.exe                单文件便携版（发给别人直接跑）
    --mode onedir     dist\\WinToolbox\\WinToolbox.exe    目录版（安装包的原料，启动快，不怕清理临时目录）
    --mode both       两种都打（默认）

为什么要 onedir：单文件包每次启动都解压到 %TEMP%\\_MEIxxxx，清理软件扫垃圾时会把正在用的
目录一起删；目录版没有这个临时目录，安装包就用它做原料。

plugins/ 是数据打包，插件里的 import 静态分析扫不到，所以 modules/、gui/ 下所有模块都
显式补 --hidden-import（v2.8.1 就栽在这上面：modules.space_monitor 没进包）。
"""

import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def hidden_imports():
    """收集 modules/、gui/ 下所有模块名（含包本身）。"""
    names = []
    for package in ("modules", "gui"):
        directory = os.path.join(ROOT, package)
        if not os.path.isdir(directory):
            continue
        names.append(package)
        for entry in sorted(os.listdir(directory)):
            if entry.endswith(".py") and entry != "__init__.py":
                names.append("%s.%s" % (package, entry[:-3]))
    return names


def base_args():
    return [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed",
        "--name", "WinToolbox",
        "--icon", os.path.join(ROOT, "assets", "app.ico"),
        "--version-file", os.path.join(ROOT, "tools", "version_info.txt"),
        "--add-data", "%s;assets" % os.path.join(ROOT, "assets"),
        "--add-data", "%s;plugins" % os.path.join(ROOT, "plugins"),
        "--distpath", os.path.join(ROOT, "dist"),
        "--workpath", os.path.join(ROOT, "build"),
        "--specpath", os.path.join(ROOT, "build"),
    ]


def build(mode):
    args = base_args()
    args.append("--onefile" if mode == "portable" else "--onedir")
    for name in hidden_imports():
        args.extend(["--hidden-import", name])
    args.append(os.path.join(ROOT, "main.py"))
    print("[打包] %s（hidden-import %d 个）" % (mode, len(hidden_imports())))
    code = subprocess.call(args, cwd=ROOT)
    if code != 0:
        print("[失败] %s 打包退出码 %d" % (mode, code))
        return code
    target = (os.path.join(ROOT, "dist", "WinToolbox.exe") if mode == "portable"
              else os.path.join(ROOT, "dist", "WinToolbox", "WinToolbox.exe"))
    if not os.path.isfile(target):
        print("[失败] 没找到产物：%s" % target)
        return 1
    size = os.path.getsize(target) / (1024 * 1024)
    print("[产物] %s  %.1f MB" % (target, size))
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("portable", "onedir", "both"), default="both")
    options = parser.parse_args()
    modes = ["portable", "onedir"] if options.mode == "both" else [options.mode]
    for mode in modes:
        code = build(mode)
        if code:
            return code
    print("版本文件：%s" % os.path.join(ROOT, "tools", "version_info.txt"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
