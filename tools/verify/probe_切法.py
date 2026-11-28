# -*- coding: utf-8 -*-
"""对比不同切法对某域名/上游的可用性（含真实证书校验）。

用法：python probe_分包策略.py <域名> <ip1,ip2,...>
输出每行的值：成功=首字节毫秒，失败=None
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from modules import net_accel  # noqa: E402


if __name__ == "__main__":
    domain = sys.argv[1] if len(sys.argv) > 1 else "github.com"
    ips = sys.argv[2].split(",") if len(sys.argv) > 2 else ["140.82.112.3"]
    for ip in ips:
        row = []
        for mode in net_accel.PATTERNS:
            ms = net_accel.frag_http_speed(ip, domain, 443, "/", 7.0, mode)
            row.append("%s=%s" % (mode, None if ms is None else round(ms)))
        print("%-16s %s" % (ip, " | ".join(row)), flush=True)
