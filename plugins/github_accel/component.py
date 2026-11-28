# -*- coding: utf-8 -*-
"""GitHub 加速：插件契约里的 create(root, hooks) -> 管理器。"""

from modules import net_accel


def create(root, hooks):
    manager = net_accel.NetAccelManager(
        root, "github", net_accel.GITHUB_DOMAINS, pool=net_accel.GITHUB_IP_POOL
    )
    if hooks.get("accel_result"):
        manager.on_result = hooks["accel_result"]
    return manager
