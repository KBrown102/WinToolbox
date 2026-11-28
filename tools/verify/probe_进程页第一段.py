"""冷启动时枚举 + 取图标各要多久（进程页第一段任务的真实成本）。"""
import sys
import time

sys.path.insert(0, r"E:\WorkSpeace\WorkSpeace_Marvis\WinToolbox")
sys.stdout.reconfigure(encoding="utf-8")

from modules import process_manager, icon_extract  # noqa: E402

t = time.perf_counter()
rows = process_manager.list_processes(with_cpu=False)
enum = (time.perf_counter() - t) * 1000

t = time.perf_counter()
for row in rows:
    exe = (row.get("exe") or "").strip()
    row["icon"] = icon_extract.extract_exe_icon(exe, 16) if exe else None
icons = (time.perf_counter() - t) * 1000

print("枚举 %d 行 %.0f ms；取图标 %.0f ms；缓存 %d 条"
      % (len(rows), enum, icons, icon_extract.cache_size()))
