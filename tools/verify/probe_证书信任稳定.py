# -*- coding: utf-8 -*-
"""反复握手，确认本机 CA 证书是否稳定被信任（排除偶发）。"""
import os
import socket
import ssl
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from modules import net_accel  # noqa: E402

DOMAIN = "github.com"
PORT = 18444
ROUNDS = 15
results = []


def serve(count):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", PORT))
    srv.listen(count)
    ctx = net_accel.leaf_context(DOMAIN)
    for _ in range(count):
        conn, _addr = srv.accept()
        try:
            wrapped = ctx.wrap_socket(conn, server_side=True)
            wrapped.recv(1024)
            wrapped.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
            wrapped.close()
        except Exception as exc:  # noqa: BLE001
            results.append(("server", type(exc).__name__, str(exc)[:70]))
    srv.close()


thread = threading.Thread(target=serve, args=(ROUNDS,), daemon=True)
thread.start()

ctx = ssl.create_default_context(cafile=net_accel.CA_CERT_PATH)
for index in range(ROUNDS):
    try:
        sock = socket.create_connection(("127.0.0.1", PORT), timeout=6)
        wrapped = ctx.wrap_socket(sock, server_hostname=DOMAIN)
        wrapped.sendall(b"GET / HTTP/1.1\r\nHost: github.com\r\n\r\n")
        wrapped.recv(200)
        wrapped.close()
    except Exception as exc:  # noqa: BLE001
        results.append((index, type(exc).__name__, str(exc)[:70]))

thread.join(timeout=30)
print("失败记录：", results if results else "无")
print("成功率：%d/%d" % (ROUNDS - len([r for r in results if r[0] != "server"]), ROUNDS))
