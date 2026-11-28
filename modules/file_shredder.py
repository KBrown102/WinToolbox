# -*- coding: utf-8 -*-
"""文件解锁与安全粉碎模块。

解锁：
    使用 Windows 重启管理器（Restart Manager）查询占用目标文件的进程，
    并可调用 RmShutdown 关闭这些程序以解除占用。

安全粉碎：
    对文件进行多轮随机数据覆写（默认 3 轮）+ 文件截断 + 随机改名，
    使原始内容无法通过常规数据恢复工具还原，最后删除文件。

注意：粉碎不可逆，请务必确认目标文件不再需要。
"""

import ctypes
import os
import secrets
import stat
from ctypes import wintypes

try:
    _rstrtmgr = ctypes.WinDLL("rstrtmgr", use_last_error=True)
except OSError:  # pragma: no cover - 非 Windows 环境
    _rstrtmgr = None

# 供 GUI 判定能力是否可用
rstrtmgr = _rstrtmgr

# ---------------------------------------------------------------- 重启管理器常量
CCH_RM_SESSION_KEY = 32
CCH_RM_MAX_APP_NAME = 255
CCH_RM_MAX_SVC_NAME = 63

RM_FORCE_SHUTDOWN = 0x00000001
RM_SHUTDOWN_ONLY_REGISTERED = 0x00000010
ERROR_MORE_DATA = 234
ERROR_SUCCESS = 0

CHUNK_SIZE = 1024 * 1024


class RM_UNIQUE_PROCESS(ctypes.Structure):
    _fields_ = [
        ("dwProcessId", wintypes.DWORD),
        ("ProcessStartTime", wintypes.FILETIME),
    ]


class RM_PROCESS_INFO(ctypes.Structure):
    _fields_ = [
        ("Process", RM_UNIQUE_PROCESS),
        ("strAppName", wintypes.WCHAR * (CCH_RM_MAX_APP_NAME + 1)),
        ("strServiceShortName", wintypes.WCHAR * (CCH_RM_MAX_SVC_NAME + 1)),
        ("ApplicationType", ctypes.c_int),
        ("AppStatus", wintypes.ULONG),
        ("TSSessionId", wintypes.DWORD),
        ("bRestartable", wintypes.BOOL),
    ]


# ---------------------------------------------------------------- 占用查询 / 解锁
def _require_rm():
    if _rstrtmgr is None:
        raise RuntimeError("当前系统不支持重启管理器（rstrtmgr.dll 不可用）")


def _start_session():
    session = wintypes.DWORD(0)
    key = ctypes.create_unicode_buffer(CCH_RM_SESSION_KEY + 1)
    code = _rstrtmgr.RmStartSession(ctypes.byref(session), 0, key)
    if code != ERROR_SUCCESS:
        raise OSError("RmStartSession 失败，错误码 %d" % code)
    return session


def _register(session, paths):
    count = len(paths)
    array = (wintypes.LPCWSTR * count)()
    for index, path in enumerate(paths):
        array[index] = path
    code = _rstrtmgr.RmRegisterResources(session, count, array, 0, None, 0, None)
    if code != ERROR_SUCCESS:
        raise OSError("RmRegisterResources 失败，错误码 %d" % code)


def get_file_lockers(paths) -> list:
    """返回正在占用（锁定）指定文件/目录的进程列表。"""
    _require_rm()
    if isinstance(paths, (str, bytes, os.PathLike)):
        paths = [paths]
    abs_paths = [os.path.abspath(str(p)) for p in paths]
    abs_paths = [p for p in abs_paths if os.path.exists(p)]
    if not abs_paths:
        raise FileNotFoundError("目标文件不存在")

    session = _start_session()
    try:
        _register(session, abs_paths)

        needed = wintypes.UINT(0)
        count = wintypes.UINT(0)
        reasons = wintypes.DWORD(0)
        code = _rstrtmgr.RmGetList(
            session, ctypes.byref(needed), ctypes.byref(count), None, ctypes.byref(reasons)
        )
        if code == ERROR_SUCCESS:
            return []
        if code != ERROR_MORE_DATA or needed.value == 0:
            raise OSError("RmGetList 失败，错误码 %d" % code)

        buffer = (RM_PROCESS_INFO * needed.value)()
        count = wintypes.UINT(needed.value)
        code = _rstrtmgr.RmGetList(
            session, ctypes.byref(needed), ctypes.byref(count), buffer, ctypes.byref(reasons)
        )
        if code not in (ERROR_SUCCESS, ERROR_MORE_DATA):
            raise OSError("RmGetList 失败，错误码 %d" % code)

        lockers = []
        for index in range(count.value):
            info = buffer[index]
            lockers.append(
                {
                    "pid": int(info.Process.dwProcessId),
                    "name": info.strAppName or "（未知进程）",
                    "type": int(info.ApplicationType),
                    "restartable": bool(info.bRestartable),
                }
            )
        return lockers
    finally:
        _rstrtmgr.RmEndSession(session)


def unlock_file(paths, force: bool = True) -> dict:
    """通过重启管理器关闭占用文件的程序以解除占用。

    force=True 时允许强制关闭（可能丢失被关闭程序未保存的数据）。
    """
    _require_rm()
    if isinstance(paths, (str, bytes, os.PathLike)):
        paths = [paths]
    abs_paths = [os.path.abspath(str(p)) for p in paths]
    abs_paths = [p for p in abs_paths if os.path.exists(p)]
    if not abs_paths:
        raise FileNotFoundError("目标文件不存在")

    lockers = get_file_lockers(abs_paths)

    session = _start_session()
    try:
        _register(session, abs_paths)
        flags = RM_SHUTDOWN_ONLY_REGISTERED
        if force:
            flags |= RM_FORCE_SHUTDOWN
        code = _rstrtmgr.RmShutdown(session, flags, None)
        if code != ERROR_SUCCESS:
            return {
                "ok": False,
                "closed": [],
                "lockers": lockers,
                "reason": "RmShutdown 失败，错误码 %d（可尝试以管理员身份运行）" % code,
            }
        return {
            "ok": True,
            "closed": lockers,
            "lockers": lockers,
            "reason": "" if lockers else "未发现占用该文件的进程",
        }
    finally:
        _rstrtmgr.RmEndSession(session)


def check_file_access(path: str) -> dict:
    """检查文件的读写可用性。"""
    result = {"path": path, "exists": os.path.exists(path), "readable": False,
              "writable": False, "locked": False, "protected": False}
    if not result["exists"]:
        return result
    try:
        with open(path, "rb"):
            result["readable"] = True
    except OSError:
        result["locked"] = True
    try:
        with open(path, "ab"):
            result["writable"] = True
    except PermissionError:
        # 只读属性或权限不足
        try:
            mode = os.stat(path).st_mode
            result["protected"] = not bool(mode & stat.S_IWRITE)
        except OSError:
            pass
    except OSError:
        result["locked"] = True
    return result


# ---------------------------------------------------------------- 安全粉碎
def shred_file(path: str, passes: int = 3, progress_cb=None) -> dict:
    """安全粉碎单个文件。

    passes: 覆写轮数（1-7），轮数越多越难恢复，耗时也越长。
    progress_cb: 回调 dict {"phase": "overwrite", "pass": 当前轮, "passes": 总轮数}
    """
    path = os.path.abspath(str(path))
    if not os.path.isfile(path):
        raise FileNotFoundError(path)

    passes = max(1, min(int(passes), 7))
    size = os.path.getsize(path)

    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass

    with open(path, "r+b", buffering=0) as handle:
        for pass_index in range(1, passes + 1):
            handle.seek(0)
            remaining = size
            while remaining > 0:
                block = min(CHUNK_SIZE, remaining)
                handle.write(secrets.token_bytes(block))
                remaining -= block
            handle.flush()
            os.fsync(handle.fileno())
            if progress_cb:
                progress_cb({"phase": "overwrite", "pass": pass_index, "passes": passes, "size": size})

        if progress_cb:
            progress_cb({"phase": "truncate", "pass": passes, "passes": passes, "size": size})
        handle.truncate(0)
        handle.flush()
        os.fsync(handle.fileno())

    # 随机改名后再删除，避免通过文件名索引恢复
    directory = os.path.dirname(path)
    temp_name = os.path.join(directory, ".shred_%s.tmp" % secrets.token_hex(8))
    os.rename(path, temp_name)
    os.remove(temp_name)

    if progress_cb:
        progress_cb({"phase": "done", "pass": passes, "passes": passes, "size": size})
    return {"path": path, "size": size, "passes": passes, "ok": True}


def shred_paths(paths, passes: int = 3, progress_cb=None) -> dict:
    """批量粉碎文件；遇到目录时递归粉碎其中的所有文件并删除空目录。"""
    file_list = []
    for raw in paths:
        target = os.path.abspath(str(raw))
        if os.path.isfile(target):
            file_list.append(target)
        elif os.path.isdir(target):
            for root, _dirs, files in os.walk(target):
                for name in files:
                    file_list.append(os.path.join(root, name))

    total = len(file_list)
    success = 0
    failed = 0
    freed = 0
    errors = []
    skipped = []

    for index, path in enumerate(file_list):
        try:
            result = shred_file(path, passes=passes)
            success += 1
            freed += result["size"]
        except (OSError, PermissionError) as exc:
            failed += 1
            if len(errors) < 20:
                errors.append("%s -> %s" % (path, exc))
        if progress_cb:
            progress_cb({"phase": "batch", "index": index + 1, "total": total})

    # 清理目录（仅删除已清空的目录）
    for raw in paths:
        target = os.path.abspath(str(raw))
        if os.path.isdir(target):
            for root, dirs, _files in os.walk(target, topdown=False):
                for name in dirs:
                    try:
                        os.rmdir(os.path.join(root, name))
                    except OSError:
                        pass
            try:
                os.rmdir(target)
            except OSError:
                skipped.append(target)

    return {
        "total": total,
        "success": success,
        "failed": failed,
        "freed": freed,
        "errors": errors,
        "skipped_dirs": skipped,
    }
