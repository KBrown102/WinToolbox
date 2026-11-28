# -*- coding: utf-8 -*-
"""Steam 商城加速：插件契约里的 create(root, hooks) -> 管理器。"""

from modules import net_accel


def create(root, hooks):
    manager = net_accel.NetAccelManager(
        root, "steam", net_accel.STEAM_DOMAINS, pool=net_accel.STEAM_IP_POOL
    )
    if hooks.get("accel_result"):
        manager.on_result = hooks["accel_result"]
    return manager
