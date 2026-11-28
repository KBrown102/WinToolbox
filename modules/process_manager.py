# -*- coding: utf-8 -*-
"""进程管理模块：枚举进程、查看资源占用与详情、结束进程。"""

import os
import time

import psutil

# 这些进程属于系统关键组件，结束时会导致蓝屏/注销/系统不可用，一律禁止操作
PROTECTED_NAMES = {
    "system",
    "system idle process",
    "registry",
    "memory compression",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "winlogon.exe",
    "services.exe",
    "lsass.exe",
    "lsaiso.exe",
    "svchost.exe",
    "dwm.exe",
    "fontdrvhost.exe",
    "audiodg.exe",
}

PROTECTED_PIDS = {0, 4}


def is_protected(pid: int, name: str = "") -> bool:
    """判断是否为受保护的系统关键进程。"""
    if pid in PROTECTED_PIDS:
        return True
    return (name or "").strip().lower() in PROTECTED_NAMES


def _is_running(proc) -> bool:
    """便宜地判断进程是否还活着（只查退出码，不枚举线程）。"""
    try:
        return bool(proc.is_running())
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def list_processes(with_cpu: bool = True, sample_interval: float = 0.1) -> list:
    """枚举当前所有进程。

    参数:
        with_cpu: 是否采样 CPU 占用（会额外等待 sample_interval 秒以获得有效值）。
    返回:
        [{"pid","name","cpu","memory","status","user","exe","create_time"}, ...]
        按内存占用降序排列。

    注意: status 是粗粒度值（运行中/已退出），由 is_running() 得出。
    不向 process_iter 索要 status 属性，因为 Windows 上它要逐进程枚举线程判断
    是否挂起，300 多个进程会多花 1.4 秒并把界面拖住；需要精确状态请用
    get_process_detail(pid)。
    """
    procs = list(
        psutil.process_iter(
            ["pid", "name", "username", "exe", "memory_info", "create_time"]
        )
    )

    if with_cpu:
        for proc in procs:
            try:
                proc.cpu_percent(None)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        time.sleep(max(0.0, sample_interval))

    rows = []
    for proc in procs:
        try:
            info = proc.info
            pid = info["pid"]
            name = info.get("name") or "?"
            cpu = 0.0
            if with_cpu:
                try:
                    cpu = float(proc.cpu_percent(None))
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    cpu = 0.0
            memory = 0
            if info.get("memory_info") is not None:
                memory = int(info["memory_info"].rss)
            rows.append(
                {
                    "pid": pid,
                    "name": name,
                    "cpu": cpu,
                    "memory": memory,
                    "status": "运行中" if _is_running(proc) else "已退出",
                    "user": info.get("username") or "",
                    "exe": info.get("exe") or "",
                    "create_time": float(info.get("create_time") or 0.0),
                    "protected": is_protected(pid, name),
                }
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    rows.sort(key=lambda r: r["memory"], reverse=True)
    return rows


def sample_cpu(rows, sample_interval: float = 0.1) -> list:
    """给已枚举好的行补 CPU 占用（两段采样，会阻塞 sample_interval 秒）。

    拆出来是为了让界面先把行显示出来，再回头把 CPU 数字填进去。
    """
    handles = {}
    for row in rows:
        pid = row.get("pid")
        if pid is None or row.get("cpu"):
            continue
        try:
            proc = psutil.Process(pid)
            proc.cpu_percent(None)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
            continue
        handles[pid] = proc

    if not handles:
        return rows

    time.sleep(max(0.0, sample_interval))
    for row in rows:
        proc = handles.get(row.get("pid"))
        if proc is None:
            continue
        try:
            row["cpu"] = float(proc.cpu_percent(None))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
            continue
    return rows


def get_process_detail(pid: int) -> dict:
    """读取单个进程的详细信息。"""
    proc = psutil.Process(pid)
    with proc.oneshot():
        detail = {
            "pid": proc.pid,
            "name": proc.name(),
            "exe": "",
            "cmdline": "",
            "cwd": "",
            "status": "",
            "user": "",
            "memory": 0,
            "memory_percent": 0.0,
            "cpu_percent": 0.0,
            "threads": 0,
            "handles": 0,
            "connections": 0,
            "create_time": 0.0,
            "parent": "",
        }
        try:
            detail["exe"] = proc.exe()
        except (psutil.AccessDenied, OSError):
            pass
        try:
            detail["cmdline"] = " ".join(proc.cmdline())
        except (psutil.AccessDenied, OSError):
            pass
        try:
            detail["cwd"] = proc.cwd()
        except (psutil.AccessDenied, OSError):
            pass
        try:
            detail["status"] = proc.status()
        except (psutil.AccessDenied, OSError):
            pass
        try:
            detail["user"] = proc.username()
        except (psutil.AccessDenied, OSError):
            pass
        try:
            mem = proc.memory_info()
            detail["memory"] = int(mem.rss)
            detail["memory_percent"] = float(proc.memory_percent())
        except (psutil.AccessDenied, OSError):
            pass
        try:
            detail["cpu_percent"] = float(proc.cpu_percent(None))
        except (psutil.AccessDenied, OSError):
            pass
        try:
            detail["threads"] = proc.num_threads()
        except (psutil.AccessDenied, OSError):
            pass
        try:
            detail["handles"] = proc.num_handles()
        except (psutil.AccessDenied, OSError, AttributeError):
            pass
        try:
            detail["connections"] = len(proc.net_connections(kind="inet"))
        except (psutil.AccessDenied, OSError, AttributeError):
            pass
        try:
            detail["create_time"] = float(proc.create_time())
        except (psutil.AccessDenied, OSError):
            pass
        try:
            parent = proc.parent()
            if parent is not None:
                detail["parent"] = "%s (PID %d)" % (parent.name(), parent.pid)
        except (psutil.AccessDenied, OSError, psutil.NoSuchProcess):
            pass
    return detail


def kill_process(pid: int, force: bool = False, timeout: float = 5.0) -> dict:
    """结束进程。

    force=False 使用 terminate()（请求优雅退出）；force=True 使用 kill()（强制结束）。
    """
    proc = psutil.Process(pid)
    name = ""
    try:
        name = proc.name()
    except (psutil.AccessDenied, psutil.NoSuchProcess):
        pass

    if is_protected(pid, name):
        return {"ok": False, "reason": "受保护的系统关键进程，禁止结束", "name": name}

    if force:
        proc.kill()
    else:
        proc.terminate()

    try:
        proc.wait(timeout=timeout)
        exited = not proc.is_running()
    except psutil.TimeoutExpired:
        exited = False
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        exited = True

    return {
        "ok": exited,
        "name": name,
        "pid": pid,
        "method": "kill" if force else "terminate",
        "reason": "" if exited else "进程未在超时时间内退出，可尝试强制结束",
    }


def suspend_process(pid: int) -> bool:
    """挂起进程（低风险反向操作，供高级用户使用）。"""
    psutil.Process(pid).suspend()
    return True


def resume_process(pid: int) -> bool:
    """恢复被挂起的进程。"""
    psutil.Process(pid).resume()
    return True
