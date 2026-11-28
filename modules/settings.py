# -*- coding: utf-8 -*-
"""组件配置持久化：后台预警 + 项目便签的设置读写（JSON）。"""

import json
import os
import time


CONFIG_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "WinToolbox")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")

# 组件插件注册进来的默认值：插件自带 defaults，宿主不再为每个组件写死
_EXTRA_DEFAULTS = {}


def register_defaults(section, defaults):
    """组件插件声明自己的配置默认值（幂等，重复注册按后者覆盖同名字段）。"""
    if not section or not isinstance(defaults, dict):
        return
    current = _EXTRA_DEFAULTS.setdefault(section, {})
    current.update(defaults)


def _defaults():
    base = {
        "space_watch": {
            "enabled": False,
            "thresholdGB": 15,
            "intervalMinutes": 30,
            "lastAlertAt": 0,
        },
        "shelf": {
            "enabled": False,
            "roots": [],
            "intervalMinutes": 60,
            "aiEnabled": False,
            "aiEndpoint": "",
            "aiModel": "",
            "aiKey": "",
            "aiJsonMode": True,
            "autoExportPath": "",
            "dockCorner": False,
        },
        "github_accel": {
            "enabled": False,
            "refreshMinutes": 10,
            "mode": "direct",
        },
        "steam_accel": {
            "enabled": False,
            "refreshMinutes": 10,
            "mode": "direct",
        },
        "update": {
            "repo": "",
            "auto": True,
            "interval_hours": 24,
            "last_check": 0,
            "skipped": "",
        },
    }
    for section, defaults in _EXTRA_DEFAULTS.items():
        merged = dict(defaults)
        merged.update(base.get(section, {}))
        base[section] = merged
    return base


def load_config() -> dict:
    """读取组件配置；文件缺失或损坏时回退默认值（不抛异常）。"""
    config = _defaults()
    try:
        if os.path.isfile(CONFIG_PATH):
            with open(CONFIG_PATH, "r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, dict):
                # 逐键合并，保证结构完整
                for key, value in _defaults().items():
                    if key in loaded and isinstance(loaded[key], dict):
                        merged = dict(value)
                        merged.update({k: v for k, v in loaded[key].items() if k in value})
                        config[key] = merged
                    elif key in loaded:
                        config[key] = loaded[key]
    except (OSError, ValueError, TypeError):
        pass
    return config


def save_config(config: dict) -> bool:
    """保存组件配置；父目录不存在时先创建。

    先写临时文件再 os.replace，主窗口与 `--app` 独立窗口同时写时
    不会读到半截 JSON（后写入的一方生效）。
    """
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        temp_path = CONFIG_PATH + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump(config, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, CONFIG_PATH)
        return True
    except OSError:
        return False


def mark_alerted(config: dict) -> None:
    """记录一次低空间提醒的时间（冷却用）。"""
    try:
        config["space_watch"]["lastAlertAt"] = int(time.time())
        save_config(config)
    except (KeyError, TypeError):
        pass
