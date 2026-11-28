# -*- coding: utf-8 -*-
"""隔离测试：本机 CA 签的证书 + _ReplaySocket 能否完成服务端握手。"""
import os
import socket
import ssl
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from modules import net_accel  # noqa: E402

DOMAIN = "github.com"
PORT = 18443


def serve(mode):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", PORT))
    srv.listen(1)
    conn, _ = srv.accept()
    conn.settimeout(4.0)
    ctx = net_accel.leaf_context(DOMAIN)
    try:
        if mode == "replay":
            first = net_accel._recv_tls_record(conn)
            print("  服务端收到首包 %d 字节，记录头=%s 声明长度=%d" % (
                len(first), first[:1].hex(), int.from_bytes(first[3:5], "big")))
            wrapped = ctx.wrap_socket(net_accel._ReplaySocket(conn, first),
                                      server_side=True)
        else:
            wrapped = ctx.wrap_socket(conn, server_side=True)
        print("  [%s] 服务端握手成功，版本=%s 加密套件=%s" % (
            mode, wrapped.version(), wrapped.cipher()[0]))
        data = wrapped.recv(1024)
        print("  [%s] 收到请求 %r" % (mode, data[:40]))
        wrapped.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
        wrapped.close()
    except Exception as exc:  # noqa: BLE001
        print("  [%s] 失败：%s %s" % (mode, type(exc).__name__, exc))
    finally:
        srv.close()


def client(ca_path):
    ctx = ssl.create_default_context(cafile=ca_path)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    sock = socket.create_connection(("127.0.0.1", PORT), timeout=8)
    try:
        wrapped = ctx.wrap_socket(sock, server_hostname=DOMAIN)
        print("  客户端握手成功，版本=%s" % wrapped.version())
        wrapped.sendall(b"GET / HTTP/1.1\r\nHost: github.com\r\n\r\n")
        print("  客户端收到 %r" % wrapped.recv(200)[:40])
        wrapped.close()
    except Exception as exc:  # noqa: BLE001
        print("  客户端失败：%s %s" % (type(exc).__name__, exc))


for mode in ("plain", "replay"):
    print("== 模式", mode)
    thread = threading.Thread(target=serve, args=(mode,), daemon=True)
    thread.start()
    client(net_accel.CA_CERT_PATH)
    thread.join(timeout=10)
