# -*- coding: utf-8 -*-
"""卸载页两段成本：枚举已安装程序、逐个取图标（冷缓存）。"""

import sys
import time

sys.path.insert(0, r"E:\WorkSpeace\WorkSpeace_Marvis\WinToolbox")
sys.stdout.reconfigure(encoding="utf-8")

from modules import app_uninstaller, icon_extract  # noqa: E402

icon_extract.clear_cache()

t = time.perf_counter()
apps = app_uninstaller.list_installed_apps()
enum = (time.perf_counter() - t) * 1000

t = time.perf_counter()
for app in apps:
    try:
        app["_icon"] = icon_extract.get_icon_for_app(app, 16)
    except Exception:  # noqa: BLE001
        app["_icon"] = None
icons = (time.perf_counter() - t) * 1000

got = sum(1 for app in apps if app.get("_icon") is not None)
print("枚举 %d 个程序 %.0f ms；取图标 %.0f ms（拿到 %d 个）；图标缓存 %d 条"
      % (len(apps), enum, icons, got, icon_extract.cache_size()))

t = time.perf_counter()
apps2 = app_uninstaller.list_installed_apps()
print("再枚举一次 %.0f ms" % ((time.perf_counter() - t) * 1000))
