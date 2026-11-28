# -*- coding: utf-8 -*-
"""验证插件不再依赖 %TEMP%\\_MEIxxxx 解压目录。

模拟冻结环境：把 plugins 复制成假 _MEIPASS，然后
    1. plugin_root() 应指向 %APPDATA%\\WinToolbox\\plugins
    2. 删掉假 _MEIPASS（模拟管家清垃圾 / 父进程被强杀后目录消失）后
    3. 重新取 plugin_root() + 加载 space_watch 的 ui 模块仍然可用
    4. 缓存命中时不重复复制（令牌相同则跳过）
"""

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from modules import plugins_host  # noqa: E402

FAILED = []


def check(name, ok, detail=""):
    print("%s %s%s" % ("[PASS]" if ok else "[FAIL]", name, ("  " + detail) if detail else ""))
    if not ok:
        FAILED.append(name)


def main():
    src = os.path.join(ROOT, "plugins")
    fake = tempfile.mkdtemp(prefix="mei_")
    bundle = os.path.join(fake, "plugins")
    shutil.copytree(src, bundle)

    cache_dir = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"),
                             "WinToolbox", "plugins")
    token_file = os.path.join(cache_dir, ".bundle")
    if os.path.isfile(token_file):
        os.remove(token_file)  # 强制这次重新同步，避免上一次的令牌让测试空过

    old = (getattr(sys, "frozen", False), getattr(sys, "_MEIPASS", None), sys.executable)
    sys.frozen = True
    sys._MEIPASS = fake

    try:
        root = plugins_host.plugin_root()
        check("冻结运行取到缓存目录", os.path.abspath(root) == os.path.abspath(cache_dir),
              root)
        check("缓存里有 manifest", plugins_host._has_manifest(cache_dir))
        for pid in ("space_watch", "shelf"):
            check("%s 的 ui.py 已落盘" % pid,
                  os.path.isfile(os.path.join(cache_dir, pid, "ui.py")))
        check("同步令牌已写入", os.path.isfile(token_file))

        # 令牌相同 -> 不改动缓存（拿一个标记文件测）
        marker = os.path.join(cache_dir, "github_accel", "keep.marker")
        with open(marker, "w", encoding="utf-8") as fh:
            fh.write("x")
        plugins_host.plugin_root()
        check("令牌命中时不重复复制", os.path.isfile(marker))
        os.remove(marker)

        # 模拟临时解压目录被清掉
        shutil.rmtree(fake, ignore_errors=True)
        check("_MEIPASS 目录已删除", not os.path.isdir(fake))

        root2 = plugins_host.plugin_root()
        check("删目录后仍指向缓存", os.path.abspath(root2) == os.path.abspath(cache_dir), root2)

        plugins = plugins_host.load_plugins(force=True)
        errors = plugins_host.errors(force=False)
        by_id = {p.id: p for p in plugins}
        check("插件清单完整", set(by_id) >= {"space_watch", "shelf", "github_accel", "steam_accel"},
              ",".join(sorted(by_id)))
        check("加载无错误", not errors, str(errors))

        space = by_id["space_watch"]
        manifest_ui = ""
        with open(os.path.join(cache_dir, "space_watch", "manifest.json"), "r",
                  encoding="utf-8") as fh:
            manifest_ui = str(json.load(fh).get("ui") or "")
        check("space_watch manifest 声明 ui", manifest_ui, manifest_ui)

        module = space.ui_module()
        check("ui 模块加载成功", callable(getattr(module, "build", None)))
        check("ui 模块文件路径在缓存里",
              os.path.abspath(module.__file__).startswith(os.path.abspath(cache_dir)),
              module.__file__)

        shelf = by_id["shelf"]
        check("shelf ui 模块也可加载", callable(getattr(shelf.ui_module(), "build", None)))
        check("github_accel 走宿主共享界面",
              by_id["github_accel"].ui_spec() == "gui.accel_ui",
              by_id["github_accel"].ui_spec())
        check("共享界面模块可加载",
              callable(getattr(by_id["github_accel"].ui_module(), "build", None)))
    finally:
        try:
            sys.frozen, sys._MEIPASS, sys.executable = old
        except AttributeError:
            pass
        shutil.rmtree(fake, ignore_errors=True)

    print("")
    if FAILED:
        print("FAILED %d 项: %s" % (len(FAILED), ", ".join(FAILED)))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
