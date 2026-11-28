# -*- coding: utf-8 -*-
"""项目便签：插件契约里的 create(root, hooks) -> 管理器。"""

from gui.shelf import ShelfManager


def create(root, hooks):
    manager = ShelfManager(root)
    if hooks.get("notify_shelf"):
        manager._on_notify = hooks["notify_shelf"]
    return manager
