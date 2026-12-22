#!/usr/bin/env python3
"""
A2S 实时查询脚本 —— 在 GitHub Actions 美区 runner 上运行。
带完整诊断：验证 runner 出站 UDP、TCP、多端口 A2S 查询。
结果写入 result.json，即使查询失败也写诊断并正常退出。
"""
import socket
import struct
import json
import sys
from datetime import datetime, timezone, timedelta

HOST = "205.178.182.27"
PORT = 27015
HEADER = b"\xff\xff\xff\xff"


def recv_full(sock):
    first, _ = sock.recvfrom(65535)
    if len(first) >= 9 and first[4:5] == b"\xfe":
        total = first[8]
        parts = {first[7]: first[9:]}
        while len(parts) < total:
            chunk, _ = sock.recvfrom(65535)
            if len(chunk) >= 9 and chunk[4:5] == b"\xfe":
                parts[chunk[7]] = chunk[9:]
        return b"".join(parts[i] for i in range(total))
    return first


def cstr(data, off):
    end = data.find(b"\x00", off)
    if end == -1:
        return "", off
    return data[off:end].decode("utf-8", "replace"), end + 1


def parse_info(data):
    if len(data) < 6 or data[4:5] != b"I":
        raise ValueError("A2S_INFO 响应类型异常: %r" % data[:8])
    off = 5
    off += 1
    name, off = cstr(data, off)
    mapname, off = cstr(data, off)
    _folder, off = cstr(data, off)
    _game, off = cstr(data, off)
    appid = struct.unpack_from("<H", data, off)[0] if off + 2 <= len(data) else 0
    off += 2
    players = data[off] if off < len(data) else 0
    max_players = data[off + 1] if off + 1 < len(data) else 0
    bots = data[off + 2] if off + 2 < len(data) else 0
    off += 5
    off += 1  # os
    off += 1  # visibility
    vacuum = data[off] if off < len(data) else 0
    off += 1
    version, off = cstr(data, off)
    return {"name": name, "map": mapname, "appid": appid, "players": players,
            "max_players": max_players, "bots": bots, "vacuum": bool(vacuum), "version": version}


def query(port, timeout=8):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        sock.sendto(HEADER + b"TSInfo\x00", (HOST, port))
        data = recv_full(sock)
        if len(data) > 4 and data[4:5] == b"A":
            challenge = data[5:9]
            sock.sendto(HEADER + b"TSInfo\x00" + challenge, (HOST, port))
            data = recv_full(sock)
        info = parse_info(data)
        players = []
        try:
            sock.sendto(HEADER + b"\x55" + b"\xff\xff\xff\xff", (HOST, port))
            p = recv_full(sock)
            if len(p) > 4 and p[4:5] == b"A":
                ch = p[5:9]
                sock.sendto(HEADER + b"\x55" + ch, (HOST, port))
                p = recv_full(sock)
            if len(p) >= 6 and p[4:5] == b"D":
                count = p[5]
                off = 6
                for _ in range(count):
                    off += 1
                    pname, off = cstr(p, off)
                    score = struct.unpack_from("<i", p, off)[0] if off + 4 <= len(p) else 0
                    off += 4
                    duration = struct.unpack_from("<f", p, off)[0] if off + 4 <= len(p) else 0
                    off += 4
                    players.append({"name": pname, "score": score, "duration": round(duration, 1)})
        except Exception as pe:
            players = [{"error": str(pe)}]
        return info, players, None
    except Exception as e:
        return None, None, "%s: %s" % (type(e).__name__, e)
    finally:
        sock.close()


def diagnose():
    d = {}
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(5)
        q = b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00" + b"\x07example\x03com\x00" + struct.pack(">HH", 1, 1)
        s.sendto(q, ("8.8.8.8", 53))
        r, _ = s.recvfrom(512)
        d["udp_outbound_dns"] = "OK (%d bytes)" % len(r)
        s.close()
    except Exception as e:
        d["udp_outbound_dns"] = "FAIL: %s" % e
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(5)
        s.connect((HOST, PORT))
        d["tcp_27015"] = "CONNECT OK"
        s.close()
    except Exception as e:
        d["tcp_27015"] = "FAIL: %s" % e
    return d


def main():
    result = {
        "host": HOST, "port": PORT,
        "queried_at_cst": datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S CST"),
        "queried_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "diagnostics": diagnose(),
        "ok": False,
    }
    for port in [27015, 27016, 27017]:
        info, players, err = query(port, timeout=8)
        if info:
            result.update({"ok": True, "query_port": port, "info": info, "players": players})
            break
        result["last_error_port_%d" % port] = err
    with open("result.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print("===A2S_RESULT_BEGIN===")
    print(json.dumps(result, ensure_ascii=False))
    print("===A2S_RESULT_END===")
    sys.exit(0)


if __name__ == "__main__":
    main()
