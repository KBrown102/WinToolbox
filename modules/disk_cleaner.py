# -*- coding: utf-8 -*-
"""磁盘垃圾清理模块。

只清理系统与软件产生的临时文件、缓存、日志，不触碰用户文档、图片、下载等个人资料。
所有删除动作仅删除文件本身，不删除目标目录结构；被占用的文件会自动跳过并计入失败数。
"""

import os
import stat

# 每个清理项需要保留的最小豁免条件：这里不做时间过滤，全部按"删除目标目录内的文件"处理。


def _env(*names):
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return None


def _join(base, *parts):
    if not base:
        return None
    return os.path.join(base, *parts)


def get_targets() -> list:
    """返回本机可用的清理目标列表。"""
    local = _env("LOCALAPPDATA")
    roaming = _env("APPDATA")
    win = _env("SystemRoot", "WINDIR") or r"C:\Windows"
    program_data = _env("ProgramData") or r"C:\ProgramData"

    candidates = [
        ("用户临时文件", _env("TEMP", "TMP"), "当前用户临时目录，需退出占用文件的程序", False),
        ("系统临时文件", os.path.join(win, "Temp"), "Windows 系统临时目录，部分文件需管理员权限", True),
        ("Windows 更新缓存", os.path.join(win, "SoftwareDistribution", "Download"), "已下载的系统更新安装包，需管理员权限", True),
        ("Windows 日志", os.path.join(win, "Logs"), "系统与组件日志，需管理员权限", True),
        ("错误报告缓存", _join(local, "Microsoft", "Windows", "WER"), "Windows 错误报告临时数据", False),
        ("内存转储文件", _join(local, "CrashDumps"), "程序崩溃转储文件", False),
        ("缩略图/图标缓存", _join(local, "Microsoft", "Windows", "Explorer"), "资源管理器缩略图与图标缓存", False),
        ("IE / 系统网络缓存", _join(local, "Microsoft", "Windows", "INetCache"), "系统网络访问缓存", False),
        ("Edge 缓存", _join(local, "Microsoft", "Edge", "User Data", "Default", "Cache"), "Edge 浏览器缓存", False),
        ("Chrome 缓存", _join(local, "Google", "Chrome", "User Data", "Default", "Cache"), "Chrome 浏览器缓存", False),
        ("系统常规转储", _join(program_data, "Microsoft", "Windows", "WER"), "全局错误报告数据，需管理员权限", True),
    ]

    targets = []
    for name, path, desc, need_admin in candidates:
        if path and os.path.isdir(path):
            targets.append(
                {
                    "name": name,
                    "path": path,
                    "desc": desc,
                    "need_admin": need_admin,
                }
            )
    return targets


def scan_target(path: str, progress_cb=None) -> dict:
    """统计目录内文件数量与总占用大小。

    progress_cb: 回调 dict {"files": 已统计文件数, "size": 累计字节}
    """
    total_size = 0
    file_count = 0
    dir_count = 0

    for root, dirs, files in os.walk(path, onerror=lambda err: None):
        dir_count += len(dirs)
        for name in files:
            full = os.path.join(root, name)
            try:
                if os.path.islink(full):
                    continue
                total_size += os.path.getsize(full)
                file_count += 1
            except OSError:
                continue
            if progress_cb and file_count % 200 == 0:
                progress_cb({"files": file_count, "size": total_size})

    if progress_cb:
        progress_cb({"files": file_count, "size": total_size})

    return {"path": path, "files": file_count, "dirs": dir_count, "size": total_size}


def clean_target(path: str, progress_cb=None, keep_subdirs: bool = True) -> dict:
    """清理目录内的文件（不删除目录结构本身，keep_subdirs=True 时保留所有子目录）。"""
    files_to_delete = []
    for root, _dirs, files in os.walk(path, onerror=lambda err: None):
        for name in files:
            full = os.path.join(root, name)
            if os.path.islink(full):
                continue
            files_to_delete.append(full)

    total = len(files_to_delete)
    deleted = failed = 0
    freed = 0
    errors = []

    for index, full in enumerate(files_to_delete):
        size = 0
        try:
            size = os.path.getsize(full)
        except OSError:
            size = 0
        try:
            os.chmod(full, stat.S_IWRITE)
        except OSError:
            pass
        try:
            os.remove(full)
            deleted += 1
            freed += size
        except OSError as exc:
            failed += 1
            if len(errors) < 20:
                errors.append("%s -> %s" % (full, exc))
        if progress_cb and (index % 50 == 0 or index == total - 1):
            progress_cb({"done": index + 1, "total": total, "deleted": deleted, "freed": freed})

    removed_dirs = 0
    if not keep_subdirs:
        for root, dirs, _files in os.walk(path, topdown=False):
            for name in dirs:
                full = os.path.join(root, name)
                try:
                    os.rmdir(full)
                    removed_dirs += 1
                except OSError:
                    pass

    return {
        "path": path,
        "deleted": deleted,
        "failed": failed,
        "freed": freed,
        "removed_dirs": removed_dirs,
        "errors": errors,
    }


def clean_targets(targets, progress_cb=None) -> dict:
    """批量清理多个目录。

    targets: [{"name":..., "path":...}, ...]
    progress_cb: 回调 dict {"name": 当前项名称, "index": 第几项, "total": 项数, "detail": 子进度}
    """
    results = []
    total = len(targets)
    for index, target in enumerate(targets):
        name = target.get("name") or target.get("path")
        path = target["path"]

        def sub_progress(detail, _name=name, _index=index):
            if progress_cb:
                progress_cb({"name": _name, "index": _index + 1, "total": total, "detail": detail})

        try:
            result = clean_target(path, progress_cb=sub_progress)
            result["name"] = name
            results.append(result)
        except Exception as exc:  # noqa: BLE001
            results.append({"name": name, "path": path, "deleted": 0, "failed": 0,
                            "freed": 0, "removed_dirs": 0, "errors": [str(exc)]})
        if progress_cb:
            progress_cb({"name": name, "index": index + 1, "total": total, "detail": None})

    summary = {
        "results": results,
        "deleted": sum(r["deleted"] for r in results),
        "failed": sum(r["failed"] for r in results),
        "freed": sum(r["freed"] for r in results),
    }
    return summary
