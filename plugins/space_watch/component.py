# -*- coding: utf-8 -*-
"""后台低空间预警：插件契约里的 create(root, hooks) -> 管理器。"""

from modules import space_monitor


def create(root, hooks):
    return space_monitor.SpaceMonitor(
        root, on_alert=hooks.get("low_space_alert")
    )
