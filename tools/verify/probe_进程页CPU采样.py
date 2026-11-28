"""验证两段式 CPU 采样是否真的拿到了占用值。"""
import sys

sys.path.insert(0, r"E:\WorkSpeace\WorkSpeace_Marvis\WinToolbox")
sys.stdout.reconfigure(encoding="utf-8")

from modules import process_manager  # noqa: E402

rows = process_manager.list_processes(with_cpu=False)
print("采样前非零 CPU 行数：", sum(1 for r in rows if r["cpu"]))
process_manager.sample_cpu(rows)
rows.sort(key=lambda r: r["cpu"], reverse=True)
print("采样后非零 CPU 行数：", sum(1 for r in rows if r["cpu"]))
for row in rows[:6]:
    print("  %-28s %5.1f%%  pid=%s" % (row["name"], row["cpu"], row["pid"]))
