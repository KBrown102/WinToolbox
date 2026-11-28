# -*- coding: utf-8 -*-
"""更新弹窗自检：三种结果态、进度、按钮状态、跳过逻辑、标题栏按钮改文案。

不弹真窗口给人点，只在内存里构造 Tk 并调用内部回调；最后截一张图存档。
"""

import os
import sys
import time
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui.update_dialog import UpdateDialog  # noqa: E402
from gui.widgets import RoundedButton  # noqa: E402
from modules import appinfo, settings, updater  # noqa: E402

FAILED = []
SHOT = os.path.join(ROOT, "build", "shot_update_dialog.png")


def check(name, ok, detail=""):
    print("%s %s%s" % ("[PASS]" if ok else "[FAIL]", name, ("  " + str(detail)) if detail else ""))
    if not ok:
        FAILED.append(name)


def grab_window(hwnd, path):
    """PrintWindow 抓窗口，不受被别的窗口挡住影响。"""
    import ctypes
    from ctypes import wintypes

    from PIL import Image

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    window_dc = user32.GetWindowDC(hwnd)
    mem_dc = gdi32.CreateCompatibleDC(window_dc)
    bitmap = gdi32.CreateCompatibleBitmap(window_dc, width, height)
    gdi32.SelectObject(mem_dc, bitmap)
    user32.PrintWindow(hwnd, mem_dc, 2)

    class Header(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    bmi = Header()
    bmi.biSize = ctypes.sizeof(Header)
    bmi.biWidth = width
    bmi.biHeight = -height
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = 0
    buffer = ctypes.create_string_buffer(width * height * 4)
    gdi32.GetDIBits(mem_dc, bitmap, 0, height, buffer, ctypes.byref(bmi), 0)
    Image.frombuffer("RGBA", (width, height), buffer, "raw", "BGRA", 0, 1).convert("RGB").save(path)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(mem_dc)
    user32.ReleaseDC(hwnd, window_dc)


def info_update():
    return {
        "ok": True, "has_update": True, "version": "2.9.2", "tag": "v2.9.2",
        "notes": "1. 新增安装包\n2. 修了组件中心插件加载\n3. 启动更快",
        "html_url": "https://github.com/demo/WinToolbox/releases/tag/v2.9.2",
        "published_at": "2026-11-28T10:00:00Z",
        "asset": {"name": "WinToolbox-Setup-2.9.2.exe", "size": 52 * 1024 * 1024,
                  "url": "https://example.com/x.exe", "digest": ""},
    }


def main():
    backup = b""
    if os.path.isfile(settings.CONFIG_PATH):
        with open(settings.CONFIG_PATH, "rb") as handle:
            backup = handle.read()
    root = tk.Tk()
    root.withdraw()
    dialog = None
    try:
        dialog = UpdateDialog(root)
        dialog.update_idletasks()

        check("标题带版本号", appinfo.APP_VERSION in dialog.title(), dialog.title())
        check("版本行显示当前版本", appinfo.APP_VERSION in dialog.version_label.cget("text"),
              dialog.version_label.cget("text"))
        check("初始安装按钮不可点", dialog.install_button._state == "disabled")
        check("初始跳过按钮不可点", dialog.skip_button._state == "disabled")

        # 有更新
        dialog._on_checked(info_update())
        dialog.update_idletasks()
        check("发现新版本文案", "发现新版本 2.9.2" in dialog.headline.cget("text"),
              dialog.headline.cget("text"))
        check("安装包体积写出来", "MB" in dialog.sub.cget("text"), dialog.sub.cget("text"))
        check("发布说明写进文本框", "新增安装包" in dialog.notes.get("1.0", "end"))
        check("有更新时可点安装", dialog.install_button._state == "normal")
        check("有更新时可点跳过", dialog.skip_button._state == "normal")

        # 进度
        dialog._on_progress(42, 22 * 1024 * 1024, 52 * 1024 * 1024)
        check("进度条到 42", int(dialog.progress.cget("value")) == 42, dialog.progress.cget("value"))
        check("进度文案带百分比", "42%" in dialog.status.cget("text"), dialog.status.cget("text"))

        # 下载失败
        dialog._on_downloaded(False, "", "网络断了")
        check("失败回滚进度", int(dialog.progress.cget("value")) == 0)
        check("失败提示可见", "网络断了" in dialog.status.cget("text"), dialog.status.cget("text"))
        check("失败后还能重试", dialog.install_button._state == "normal")

        # 已是最新
        dialog._on_checked({"ok": True, "has_update": False, "version": appinfo.__version__,
                            "notes": ""})
        check("已最新文案", "已是最新版本" in dialog.headline.cget("text"))
        check("已最新时安装按钮禁用", dialog.install_button._state == "disabled")
        check("说明为空时给占位", "没有写发布说明" in dialog.notes.get("1.0", "end"))

        # 检查失败
        dialog._on_checked({"ok": False, "error": "连不上 GitHub，检查网络或代理"})
        check("失败标题", dialog.headline.cget("text") == "检查失败")
        check("失败原因可见", "连不上 GitHub" in dialog.sub.cget("text"))

        # 跳过
        dialog._on_checked(info_update())
        dialog._skip_version()
        check("跳过写进配置", updater.state().get("skipped") == "2.9.2", updater.state())
        check("跳过后按钮禁用", dialog.skip_button._state == "disabled")
        check("跳过后不再提醒", not updater.needs_attention(info_update()))
        updater.save_state(skipped="")

        # 更新源是内置的，界面上只读
        check("界面显示内置更新源", appinfo.DEFAULT_UPDATE_REPO in dialog.repo_label.cget("text"),
              dialog.repo_label.cget("text"))
        check("没有可编辑的更新源输入框", not hasattr(dialog, "repo_var"))
        dialog._on_checked(info_update())
        check("内置源下检查结果照常渲染", "发现新版本" in dialog.headline.cget("text"))

        # 标题栏按钮改文案
        button = RoundedButton(root, "检查更新")
        button.set_text("有新版本 2.9.2")
        button.set_accent(True)
        check("按钮文案可改", button.cget("text") == "有新版本 2.9.2", button.cget("text"))
        button.destroy()

        # 截图存档（主窗口摆到屏幕外，弹窗正常显示后拍一张）
        root.deiconify()
        root.geometry("1x1+3000+3000")
        root.update()
        dialog.deiconify()
        dialog.geometry("720x600+%d+%d" % (200, 120))
        dialog._on_checked(info_update())
        for _ in range(15):
            root.update()
            dialog.update()
            time.sleep(0.1)
        try:
            os.makedirs(os.path.dirname(SHOT), exist_ok=True)
            hwnd = int(dialog.wm_frame(), 16)
            grab_window(hwnd, SHOT)
            check("截图存档", os.path.getsize(SHOT) > 20000,
                  "%s %dx%d %.1f KB" % (SHOT, dialog.winfo_width(), dialog.winfo_height(),
                                        os.path.getsize(SHOT) / 1024))
        except Exception as exc:  # 截图失败不算功能失败
            print("[WARN] 截图失败：%s" % exc)
    finally:
        if dialog is not None:
            try:
                dialog.destroy()
            except tk.TclError:
                pass
        root.destroy()
        if backup:
            with open(settings.CONFIG_PATH, "wb") as handle:
                handle.write(backup)

    print("")
    if FAILED:
        print("FAILED %d 项：%s" % (len(FAILED), ", ".join(FAILED)))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
