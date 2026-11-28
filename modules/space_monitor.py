# -*- coding: utf-8 -*-
"""后台低空间预警：常驻轮询磁盘剩余空间，低于阈值时提醒（带冷却）。

不调用 AI、不消耗额外资源；轮询在主线程用 root.after 驱动，
检查逻辑本身是纯函数，可单独测试。
"""

import os
import time

import psutil


def disk_free_bytes(path: str) -> int:
    """指定路径所在磁盘的剩余字节数；路径无效时返回 0。"""
    try:
        usage = psutil.disk_usage(path)
        return usage.free
    except Exception:  # noqa: BLE001
        return 0


def lowest_free_bytes(include_drives=None) -> tuple:
    """在所有固定盘（或指定盘）中找剩余空间最小的，返回 (path, free_bytes)。

    include_drives: 例如 ["C:", "D:"]；为 None 时自动枚举全部固定盘。
    """
    best_path, best_free = None, None
    targets = []
    if include_drives:
        targets = [(drive, drive + "\\") for drive in include_drives]
    else:
        try:
            for part in psutil.disk_partitions(all=False):
                if part.fstype:  # 跳过无文件系统的分区
                    targets.append((part.device, part.mountpoint))
        except Exception:  # noqa: BLE001
            targets.append((os.environ.get("SystemDrive", "C:") + "\\",))
    for device, mount in targets:
        free = disk_free_bytes(mount or device)
        if best_free is None or free < best_free:
            best_free = free
            best_path = mount or device
    return best_path, best_free or 0


class SpaceMonitor:
    """后台低空间预警组件。

    用法：
        monitor = SpaceMonitor(root, on_alert=callback)
        monitor.start(config)   # config = settings.load_config()["space_watch"]
        monitor.stop()
    on_alert(free_gb, threshold_gb, path) 在主线程（Tk）中回调。
    """

    COOLDOWN_SECONDS = 6 * 3600  # 提醒后静默 6 小时

    def __init__(self, root, on_alert=None):
        self.root = root
        self.on_alert = on_alert
        self._enabled = False
        self._threshold_bytes = 15 * 1024 ** 3
        self._interval_ms = 30 * 60 * 1000
        self._last_alert_at = 0
        self._job = None

    # ------------------------------------------------------------ 配置
    def apply(self, section: dict) -> None:
        """套用一组配置（space_watch 小节）。"""
        try:
            enabled = bool(section.get("enabled", False))
        except (TypeError, ValueError):
            enabled = False
        try:
            threshold_gb = max(1.0, float(section.get("thresholdGB", 15)))
        except (TypeError, ValueError):
            threshold_gb = 15.0
        try:
            interval_minutes = max(1, int(section.get("intervalMinutes", 30)))
        except (TypeError, ValueError):
            interval_minutes = 30
        self._enabled = enabled
        self._threshold_bytes = int(threshold_gb * 1024 ** 3)
        self._interval_ms = max(30 * 1000, interval_minutes * 60 * 1000)
        try:
            self._last_alert_at = int(section.get("lastAlertAt", 0))
        except (TypeError, ValueError):
            self._last_alert_at = 0
        if not self._enabled:
            self.stop()
        elif self._job is None:
            self._tick()  # 立即检查一次，再进入轮询

    # ------------------------------------------------------------ 生命周期
    def start(self) -> None:
        """用当前配置开始轮询（apply 已设置参数）。"""
        if not self._enabled or self._job is not None:
            return
        self._tick()

    def stop(self) -> None:
        if self._job is not None:
            try:
                self.root.after_cancel(self._job)
            except Exception:  # noqa: BLE001
                pass
            self._job = None

    def _tick(self) -> None:
        self._job = None
        if not self._enabled:
            return
        try:
            self._check_once()
        finally:
            try:
                self._job = self.root.after(self._interval_ms, self._tick)
            except Exception:  # noqa: BLE001
                self._job = None

    def _check_once(self) -> None:
        """执行一次检查：剩余空间低于阈值且冷却期已过则提醒。"""
        path, free = lowest_free_bytes()
        if path is None:
            return
        free_gb = free / 1024 ** 3
        threshold_gb = self._threshold_bytes / 1024 ** 3
        if free < self._threshold_bytes:
            now = int(time.time())
            if now - self._last_alert_at >= self.COOLDOWN_SECONDS:
                self._last_alert_at = now
                if self.on_alert is not None:
                    try:
                        self.on_alert(free_gb, threshold_gb, path)
                    except Exception:  # noqa: BLE001
                        pass
