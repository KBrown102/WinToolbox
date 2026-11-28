# -*- coding: utf-8 -*-
"""内存清理模块。

功能：
1. 读取系统内存状态（物理内存 / 提交内存 / 使用率）；
2. 读取 Windows 内存明细（待机缓存 / 空闲 / 已修改页 / 文件缓存），用于对口径；
3. 清空所有可访问进程的工作集（EmptyWorkingSet），把进程暂不使用的物理内存归还系统；
4. 清空待机列表（NtSetSystemInformation + MemoryPurgeStandbyList），需要管理员权限；
5. 尝试释放系统文件缓存（需要管理员权限 + SeIncreaseQuotaPrivilege）。

说明：
    EmptyWorkingSet 只是让系统把进程工作集中的"暂时不用"的页面移走：私有页多数落到
    已修改页列表（等写盘），共享的文件页落到待机列表。两者都还在物理内存里，所以
    "可用内存"（= 待机 + 空闲）通常不会明显上涨，涨的只是进程工作集这个小了多少。
    真正把待机列表变回空闲的动作是 purge_standby()，代价是文件缓存失效、常用程序
    下次访问要重新读盘，收益是数字，不是速度。
"""

import ctypes
import os
from ctypes import wintypes

import psutil

# ---------------------------------------------------------------- Win32 常量
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_SET_QUOTA = 0x0100

_kernel32 = None
_psapi = None
_advapi32 = None
_pdh = None

PDH_FMT_LARGE = 0x00000400

# 只取需要的几个计数器，名字用英文，PdhAddEnglishCounterW 在中文系统上同样可用。
MEMORY_COUNTERS = {
    "available": r"\Memory\Available Bytes",
    "standby_core": r"\Memory\Standby Cache Core Bytes",
    "standby_normal": r"\Memory\Standby Cache Normal Priority Bytes",
    "standby_reserve": r"\Memory\Standby Cache Reserve Bytes",
    "free_zero": r"\Memory\Free & Zero Page List Bytes",
    "modified": r"\Memory\Modified Page List Bytes",
    "cache": r"\Memory\Cache Bytes",
}


class PDH_FMT_COUNTERVALUE_UNION(ctypes.Union):
    _fields_ = [
        ("longValue", ctypes.c_long),
        ("doubleValue", ctypes.c_double),
        ("largeValue", ctypes.c_longlong),
        ("AnsiStringValue", ctypes.c_char_p),
        ("WideStringValue", ctypes.c_wchar_p),
    ]


class PDH_FMT_COUNTERVALUE(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("CStatus", wintypes.DWORD), ("u", PDH_FMT_COUNTERVALUE_UNION)]


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _libs():
    """惰性加载并配置 Win32 动态库（避免导入期即失败）。"""
    global _kernel32, _psapi, _advapi32
    if _kernel32 is None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        adv = ctypes.WinDLL("advapi32", use_last_error=True)

        k32.GlobalMemoryStatusEx.argtypes = [ctypes.c_void_p]
        k32.GlobalMemoryStatusEx.restype = wintypes.BOOL

        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.OpenProcess.restype = wintypes.HANDLE

        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL

        k32.GetCurrentProcess.argtypes = []
        k32.GetCurrentProcess.restype = wintypes.HANDLE

        k32.SetSystemFileCacheSize.argtypes = [ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD]
        k32.SetSystemFileCacheSize.restype = wintypes.BOOL

        psapi.EmptyWorkingSet.argtypes = [wintypes.HANDLE]
        psapi.EmptyWorkingSet.restype = wintypes.BOOL
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL

        adv.OpenProcessToken.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.HANDLE),
        ]
        adv.OpenProcessToken.restype = wintypes.BOOL
        adv.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
        adv.LookupPrivilegeValueW.restype = wintypes.BOOL
        adv.AdjustTokenPrivileges.argtypes = [
            wintypes.HANDLE,
            wintypes.BOOL,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        adv.AdjustTokenPrivileges.restype = wintypes.BOOL

        _kernel32, _psapi, _advapi32 = k32, psapi, adv
    return _kernel32, _psapi, _advapi32


# ---------------------------------------------------------------- 内存状态
def get_memory_info() -> dict:
    """读取系统内存状态，返回字节数与使用率。"""
    k32, _, _ = _libs()
    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if not k32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError(ctypes.get_last_error())

    total = int(status.ullTotalPhys)
    avail = int(status.ullAvailPhys)
    return {
        "total": total,
        "available": avail,
        "used": total - avail,
        "percent": float(status.dwMemoryLoad),
        "page_total": int(status.ullTotalPageFile),
        "page_available": int(status.ullAvailPageFile),
    }


def _pdh_lib():
    """惰性加载 pdh.dll（性能计数器 API）。"""
    global _pdh
    if _pdh is None:
        pdh = ctypes.WinDLL("pdh", use_last_error=True)
        pdh.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE)]
        pdh.PdhOpenQueryW.restype = wintypes.DWORD
        pdh.PdhAddEnglishCounterW.argtypes = [
            wintypes.HANDLE, wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE)
        ]
        pdh.PdhAddEnglishCounterW.restype = wintypes.DWORD
        pdh.PdhCollectQueryData.argtypes = [wintypes.HANDLE]
        pdh.PdhCollectQueryData.restype = wintypes.DWORD
        pdh.PdhGetFormattedCounterValue.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
            ctypes.POINTER(PDH_FMT_COUNTERVALUE)
        ]
        pdh.PdhGetFormattedCounterValue.restype = wintypes.DWORD
        pdh.PdhCloseQuery.argtypes = [wintypes.HANDLE]
        pdh.PdhCloseQuery.restype = wintypes.DWORD
        _pdh = pdh
    return _pdh


def get_memory_details() -> dict:
    """读取 Windows 内存明细（待机缓存 / 空闲 / 已修改页 / 文件缓存）。

    中文系统上性能计数器名字是本地化的，这里统一用 PdhAddEnglishCounterW 走英文名。
    任一环节失败都返回 ok=False 的空结构，不抛异常、不影响主界面。
    """
    result = {
        "ok": False,
        "available": 0,
        "standby": 0,
        "standby_core": 0,
        "standby_normal": 0,
        "standby_reserve": 0,
        "free_zero": 0,
        "modified": 0,
        "cache": 0,
    }
    try:
        pdh = _pdh_lib()
        query = wintypes.HANDLE()
        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(query)) != 0:
            return result
        try:
            counters = {}
            for key, path in MEMORY_COUNTERS.items():
                handle = wintypes.HANDLE()
                if pdh.PdhAddEnglishCounterW(query, path, 0, ctypes.byref(handle)) == 0:
                    counters[key] = handle
            if not counters:
                return result
            pdh.PdhCollectQueryData(query)
            pdh.PdhCollectQueryData(query)
            for key, handle in counters.items():
                value = PDH_FMT_COUNTERVALUE()
                if (
                    pdh.PdhGetFormattedCounterValue(handle, PDH_FMT_LARGE, None, ctypes.byref(value)) == 0
                    and value.CStatus == 0
                ):
                    result[key] = int(value.largeValue)
            result["standby"] = (
                result["standby_core"] + result["standby_normal"] + result["standby_reserve"]
            )
            result["ok"] = bool(counters)
        finally:
            pdh.PdhCloseQuery(query)
    except Exception:
        return result
    return result


def get_top_processes(limit: int = 10) -> list:
    """按内存占用返回前 N 个进程。"""
    rows = []
    for proc in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            info = proc.info
            mem = info["memory_info"].rss if info.get("memory_info") else 0
            rows.append({"pid": info["pid"], "name": info.get("name") or "?", "memory": mem})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    rows.sort(key=lambda r: r["memory"], reverse=True)
    return rows[:limit]


# ---------------------------------------------------------------- 清理动作
def empty_working_sets(exclude_pids=None, progress_cb=None) -> dict:
    """清空所有可访问进程的工作集。

    参数:
        exclude_pids: 需要跳过的 PID 集合（本身始终跳过）。
        progress_cb:  回调 (已完成数, 总数)。

    返回:
        {"success": 成功数, "failed": 失败数,
         "trimmed": 成功摘除的工作集字节数, "freed": 可用内存增量(字节)}
    """
    k32, psapi, _ = _libs()
    skip = set(exclude_pids or [])
    skip.add(os.getpid())

    before = get_memory_info()["available"]
    pids = psutil.pids()
    total = len(pids)
    success = failed = 0
    trimmed = 0

    for index, pid in enumerate(pids):
        if pid in skip or pid <= 4:
            continue
        handle = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_SET_QUOTA, False, pid)
        if not handle:
            handle = k32.OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_SET_QUOTA, False, pid
            )
        if not handle:
            failed += 1
            if progress_cb:
                progress_cb(index + 1, total)
            continue
        try:
            memory = PROCESS_MEMORY_COUNTERS()
            memory.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
            working_set = 0
            if psapi.GetProcessMemoryInfo(handle, ctypes.byref(memory), memory.cb):
                working_set = int(memory.WorkingSetSize)
            if psapi.EmptyWorkingSet(handle):
                success += 1
                trimmed += working_set
            else:
                failed += 1
        finally:
            k32.CloseHandle(handle)
        if progress_cb:
            progress_cb(index + 1, total)

    after = get_memory_info()["available"]
    return {
        "success": success,
        "failed": failed,
        "trimmed": trimmed,
        "freed": max(0, after - before),
    }


def _enable_privilege(name: str) -> bool:
    """为当前进程启用指定特权（用于释放系统文件缓存）。"""
    _, _, adv = _libs()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    class LUID(ctypes.Structure):
        _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]

    class LUID_AND_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("Luid", LUID), ("Attributes", wintypes.DWORD)]

    class TOKEN_PRIVILEGES(ctypes.Structure):
        _fields_ = [
            ("PrivilegeCount", wintypes.DWORD),
            ("Privileges", LUID_AND_ATTRIBUTES * 1),
        ]

    TOKEN_ADJUST_PRIVILEGES = 0x0020
    TOKEN_QUERY = 0x0008
    SE_PRIVILEGE_ENABLED = 0x00000002

    token = wintypes.HANDLE()
    if not adv.OpenProcessToken(
        kernel32.GetCurrentProcess(),
        TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY,
        ctypes.byref(token),
    ):
        return False
    try:
        luid = LUID()
        if not adv.LookupPrivilegeValueW(None, name, ctypes.byref(luid)):
            return False
        privileges = TOKEN_PRIVILEGES()
        privileges.PrivilegeCount = 1
        privileges.Privileges[0].Luid = luid
        privileges.Privileges[0].Attributes = SE_PRIVILEGE_ENABLED
        if not adv.AdjustTokenPrivileges(token, False, ctypes.byref(privileges), 0, None, None):
            return False
        return ctypes.get_last_error() == 0
    finally:
        kernel32.CloseHandle(token)


def flush_system_cache() -> bool:
    """尽力释放系统文件缓存（需管理员权限，失败返回 False，不影响其它功能）。"""
    k32, _, _ = _libs()
    try:
        _enable_privilege("SeIncreaseQuotaPrivilege")
    except Exception:
        pass
    try:
        size_max = ctypes.c_size_t(-1).value
        ok1 = bool(k32.SetSystemFileCacheSize(0, 0, 0))
        ok2 = bool(k32.SetSystemFileCacheSize(size_max, size_max, 0))
        return ok1 and ok2
    except Exception:
        return False


# ---------------------------------------------------------------- 清空待机列表
SYSTEM_MEMORY_LIST_INFORMATION = 0x50
MEMORY_PURGE_STANDBY_LIST = 4


def purge_standby() -> dict:
    """清空待机列表（standby list），把可回收缓存页变回空闲页。

    这是腾讯电脑管家那类"内存临时垃圾"真正对应的动作，也是本工具此前缺的一环。
    代价：文件缓存随之失效，常用程序下次访问要重新读盘；可用内存不会变多
    （可用 = 待机 + 空闲，本来就把待机算在内），只是"已缓存"变成"空闲"。

    返回:
        {"ok": bool, "status": NTSTATUS, "error": 失败说明}
    """
    try:
        ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
        ntdll.NtSetSystemInformation.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
        ntdll.NtSetSystemInformation.restype = ctypes.c_long
        try:
            _enable_privilege("SeProfileSingleProcessPrivilege")
        except Exception:
            pass
        k32, _, _ = _libs()
        try:
            _enable_privilege("SeIncreaseQuotaPrivilege")
        except Exception:
            pass
        command = wintypes.ULONG(MEMORY_PURGE_STANDBY_LIST)
        status = ntdll.NtSetSystemInformation(
            SYSTEM_MEMORY_LIST_INFORMATION, ctypes.byref(command), ctypes.sizeof(command)
        )
        ok = status == 0
        return {
            "ok": ok,
            "status": int(status),
            "error": "" if ok else "NTSTATUS 0x%08X（通常是没有管理员权限）" % (status & 0xFFFFFFFF),
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "status": -1, "error": str(exc)}
