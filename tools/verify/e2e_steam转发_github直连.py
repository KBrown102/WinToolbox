import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
"""Steam 分片转发 + GitHub 直连模式验证（同一脚本串行跑，结束还原 hosts）。"""
import ctypes
import time
import tkinter as tk
import urllib.request

from modules import net_accel

HOSTS = net_accel.HOSTS_PATH
with open(HOSTS, "r", encoding="utf-8", errors="replace") as handle:
    ORIGINAL = handle.read()

root = tk.Tk()
root.withdraw()
code = 1


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        root.update()
        time.sleep(0.1)


steam = net_accel.NetAccelManager(root, "steam", net_accel.STEAM_DOMAINS,
                                  pool=net_accel.STEAM_IP_POOL)
github = net_accel.NetAccelManager(root, "github", net_accel.GITHUB_DOMAINS,
                                   pool=net_accel.GITHUB_IP_POOL)
try:
    # ---- 1. Steam 分片转发 ----
    steam.apply({"enabled": True, "mode": "relay", "refreshMinutes": 10})
    pump(1.5)
    print("steam listening =", steam.relay_status().get("listening"),
          "errors =", steam.relay_status().get("errors"))
    print("steam hosts 条目 =", len(net_accel.accel_status("steam")))
    for _ in range(160):
        pump(0.5)
        if not steam._running and (steam.last_mapping or steam.last_failed):
            break
    print("steam 已排序域名 =", len(steam.last_mapping),
          "失败 =", steam.last_failed)
    req = urllib.request.Request("https://store.steampowered.com/",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        print("GET store.steampowered.com ->", resp.status,
              resp.read(120)[:80])
        assert resp.status == 200

    # ---- 2. GitHub 切直连模式（转发必须停止）----
    github.apply({"enabled": True, "mode": "direct", "refreshMinutes": 10})
    pump(1.0)
    print("github relay listening (direct 模式应为空) =",
          github.relay_status().get("listening"))
    assert not github.relay_status().get("listening"), "直连模式仍占用端口"
    for _ in range(60):
        pump(0.5)
        if github.last_mapping:
            break
    entries = net_accel.accel_status("github")
    print("github 直连条目 =", len(entries), "首条 =", entries[0] if entries else None)
    assert entries and not entries[0].endswith("-> 127.0.0.1"), "直连模式仍写本机"
    req = urllib.request.Request("https://github.com/",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        print("GET github.com (direct) ->", resp.status)
        assert resp.status == 200
    code = 0
finally:
    for manager in (steam, github):
        try:
            manager.stop()
        except Exception:  # noqa: BLE001
            pass
    pump(0.5)
    with open(HOSTS, "w", encoding="utf-8", newline="\r\n") as handle:
        handle.write(ORIGINAL)
    net_accel.flush_dns()
    print("剩余条目 github/steam =",
          len(net_accel.accel_status("github")),
          len(net_accel.accel_status("steam")))
    root.destroy()

raise SystemExit(code)
