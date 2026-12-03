# -*- coding: utf-8 -*-
"""磁盘垃圾清理模块。

只清理系统与软件产生的临时文件、缓存、日志，不触碰用户文档、图片、下载等个人资料。
所有删除动作仅删除文件本身，不删除目标目录结构；被占用的文件会自动跳过并计入失败数。
"""

import os
import stat
import threading
import time
from concurrent.futures import ThreadPoolExecutor

# 每个清理项需要保留的最小豁免条件：这里不做时间过滤，全部按"删除目标目录内的文件"处理。

CATEGORY_ORDER = ("临时文件", "系统更新缓存", "日志与转储", "浏览器缓存", "缩略图缓存")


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
        ("用户临时文件", _env("TEMP", "TMP"), "当前用户临时目录，需退出占用文件的程序", False, "临时文件"),
        ("系统临时文件", os.path.join(win, "Temp"), "Windows 系统临时目录，部分文件需管理员权限", True, "临时文件"),
        ("Windows 更新缓存", os.path.join(win, "SoftwareDistribution", "Download"), "已下载的系统更新安装包，需管理员权限", True, "系统更新缓存"),
        ("Windows 日志", os.path.join(win, "Logs"), "系统与组件日志，需管理员权限", True, "日志与转储"),
        ("错误报告缓存", _join(local, "Microsoft", "Windows", "WER"), "Windows 错误报告临时数据", False, "日志与转储"),
        ("内存转储文件", _join(local, "CrashDumps"), "程序崩溃转储文件", False, "日志与转储"),
        ("缩略图/图标缓存", _join(local, "Microsoft", "Windows", "Explorer"), "资源管理器缩略图与图标缓存", False, "缩略图缓存"),
        ("IE / 系统网络缓存", _join(local, "Microsoft", "Windows", "INetCache"), "系统网络访问缓存", False, "浏览器缓存"),
        ("Edge 缓存", _join(local, "Microsoft", "Edge", "User Data", "Default", "Cache"), "Edge 浏览器缓存", False, "浏览器缓存"),
        ("Chrome 缓存", _join(local, "Google", "Chrome", "User Data", "Default", "Cache"), "Chrome 浏览器缓存", False, "浏览器缓存"),
        ("系统常规转储", _join(program_data, "Microsoft", "Windows", "WER"), "全局错误报告数据，需管理员权限", True, "日志与转储"),
    ]

    targets = []
    for name, path, desc, need_admin, category in candidates:
        if path and os.path.isdir(path):
            targets.append(
                {
                    "name": name,
                    "path": path,
                    "desc": desc,
                    "need_admin": need_admin,
                    "category": category,
                }
            )
    return targets


def scan_target(path: str, progress_cb=None) -> dict:
    """统计目录内文件数量与总占用大小。

    用 scandir 的 DirEntry 一路走：目录项的类型和大小都在枚举时一并取到，
    比 os.walk + os.path.getsize 每个文件少一次系统调用，目录大的时候差得明显。

    progress_cb: 回调 dict {"files": 已统计文件数, "size": 累计字节}
    """
    total_size = 0
    file_count = 0
    dir_count = 0
    stack = [path]

    while stack:
        folder = stack.pop()
        try:
            with os.scandir(folder) as handle:
                entries = list(handle)
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    dir_count += 1
                    stack.append(entry.path)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
                total_size += entry.stat(follow_symlinks=False).st_size
                file_count += 1
            except OSError:
                continue
            if progress_cb and file_count % 500 == 0:
                progress_cb({"files": file_count, "size": total_size})

    if progress_cb:
        progress_cb({"files": file_count, "size": total_size})

    return {"path": path, "files": file_count, "dirs": dir_count, "size": total_size}


def clean_target(path: str, progress_cb=None, keep_subdirs: bool = True, cancel=None) -> dict:
    """清理目录内的文件（不删除目录结构本身，keep_subdirs=True 时保留所有子目录）。

    cancel: threading.Event，置位后不再往下删（已删掉的文件不回滚）。
    """
    files_to_delete = []
    for root, _dirs, files in os.walk(path, onerror=lambda err: None):
        for name in files:
            full = os.path.join(root, name)
            if os.path.islink(full):
                continue
            files_to_delete.append(full)
        if cancel is not None and cancel.is_set():
            break

    total = len(files_to_delete)
    deleted = failed = 0
    freed = 0
    errors = []
    cancelled = False

    for index, full in enumerate(files_to_delete):
        if cancel is not None and cancel.is_set():
            cancelled = True
            break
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
        "total": total,
        "cancelled": cancelled,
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


class CleanJob:
    """一次清理任务：按选中项顺序删，每 50 个文件回一次进度。

    清理不想并发跑：同一块盘上多线程删只会让磁头乱跳，进度也不好看。
    一项一项来，前端轮询 state() 就能画「已清理 N 项」和总体进度条。
    """

    def __init__(self, targets):
        self.items = [{
            "name": t["name"],
            "path": t["path"],
            "category": t.get("category") or "临时文件",
            "status": "waiting",
            "total": 0,
            "done": 0,
            "deleted": 0,
            "failed": 0,
            "freed": 0,
            "error": "",
        } for t in targets]
        self.total_items = len(self.items)
        self.done_items = 0
        self.running = False
        self.cancelled = False
        self.started = 0.0
        self.finished = 0.0
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread = None

    def start(self):
        if self._thread:
            return self.state()
        self.running = True
        self.started = time.time()
        self._thread = threading.Thread(target=self._run, name="disk-clean", daemon=True)
        self._thread.start()
        return self.state()

    def cancel(self):
        self._cancel.set()
        with self._lock:
            self.cancelled = True
        return self.state()

    def _run(self):
        try:
            for index in range(len(self.items)):
                if self._cancel.is_set():
                    break
                self._one(index)
        finally:
            with self._lock:
                self.running = False
                self.finished = time.time()

    def _one(self, index):
        item = self.items[index]
        with self._lock:
            item["status"] = "cleaning"

        def progress(detail):
            with self._lock:
                if detail.get("total"):
                    item["total"] = detail["total"]
                item["done"] = int(detail.get("done") or 0)
                item["deleted"] = int(detail.get("deleted") or 0)
                item["freed"] = int(detail.get("freed") or 0)

        try:
            result = clean_target(item["path"], progress_cb=progress, cancel=self._cancel)
            with self._lock:
                item["status"] = "cancel" if result["cancelled"] else "done"
                item["total"] = result["total"]
                item["done"] = result["deleted"] + result["failed"]
                item["deleted"] = result["deleted"]
                item["failed"] = result["failed"]
                item["freed"] = result["freed"]
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                item["status"] = "error"
                item["error"] = "%s: %s" % (type(exc).__name__, exc)
        finally:
            with self._lock:
                self.done_items += 1

    def state(self):
        with self._lock:
            start = self.started or time.time()
            end = self.finished or time.time()
            return {
                "running": self.running,
                "finished": bool(self.finished),
                "cancelled": self.cancelled,
                "total": self.total_items,
                "done": self.done_items,
                "filesTotal": sum(item["total"] for item in self.items),
                "filesDone": sum(item["done"] for item in self.items),
                "deleted": sum(item["deleted"] for item in self.items),
                "failed": sum(item["failed"] for item in self.items),
                "freed": sum(item["freed"] for item in self.items),
                "elapsed": round(max(end - start, 0.0), 1),
                "items": [dict(item) for item in self.items],
            }


class ScanJob:
    """一次垃圾扫描任务。

    几个目标目录并行扫（默认 3 个线程，机械盘上 3 个已经够，再多只会抢磁道），
    每个目标的状态单独记，前端每 300ms 轮询 state() 就能画进度、分组和状态点。
    """

    def __init__(self, targets, workers=3):
        self.items = [{
            "name": t["name"],
            "path": t["path"],
            "category": t.get("category") or "临时文件",
            "status": "waiting",
            "files": 0,
            "size": 0,
            "dirs": 0,
            "error": "",
        } for t in targets]
        self.total = len(self.items)
        self.done = 0
        self.running = False
        self.started = 0.0
        self.finished = 0.0
        self._lock = threading.Lock()
        self._workers = max(1, min(int(workers), self.total or 1))
        self._thread = None

    def start(self):
        if self._thread:
            return self.state()
        self.running = True
        self.started = time.time()
        self._thread = threading.Thread(target=self._run, name="disk-scan", daemon=True)
        self._thread.start()
        return self.state()

    def _run(self):
        try:
            with ThreadPoolExecutor(max_workers=self._workers) as pool:
                futures = [pool.submit(self._one, index) for index in range(self.total)]
                for future in futures:
                    future.result()
        finally:
            with self._lock:
                self.running = False
                self.finished = time.time()

    def _one(self, index):
        item = self.items[index]

        def progress(detail):
            with self._lock:
                item["files"] = detail["files"]
                item["size"] = detail["size"]

        with self._lock:
            item["status"] = "scanning"
        try:
            stats = scan_target(item["path"], progress_cb=progress)
            with self._lock:
                item["status"] = "done"
                item["files"] = stats["files"]
                item["size"] = stats["size"]
                item["dirs"] = stats["dirs"]
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                item["status"] = "error"
                item["error"] = "%s: %s" % (type(exc).__name__, exc)
        finally:
            with self._lock:
                self.done += 1

    def state(self):
        with self._lock:
            start = self.started or time.time()
            end = self.finished or time.time()
            return {
                "running": self.running,
                "finished": bool(self.finished),
                "total": self.total,
                "done": self.done,
                "files": sum(item["files"] for item in self.items),
                "size": sum(item["size"] for item in self.items),
                "elapsed": round(max(end - start, 0.0), 1),
                "items": [dict(item) for item in self.items],
            }
