#!/usr/bin/env python3
"""
A2S 实时查询脚本 —— 在 GitHub Actions 美区 runner 上运行。
直接向 TF2 服务器发 UDP A2S 查询（含 challenge 处理 + 分片重组），
拿到秒级实时的在线人数、地图、玩家列表。
结果写入 result.json 并输出到 stdout。
"""
import socket
import struct
import json
import sys
import time
from datetime import datetime, timezone, timedelta

HOST = "205.178.182.27"
PORT = 27015
HEADER = b"\xff\xff\xff\xff"
TIMEOUT = 6


def recv_full(sock):
    """接收一个完整 A2S 响应，自动处理 0xFE 分片包。"""
    first, _ = sock.recvfrom(65535)
    # 分片包: FF FF FF FF FE [id:4] [total:1] [index:1] [payload...]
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


def query_info(sock):
    """A2S_INFO：服务器名/地图/人数/版本。"""
    sock.sendto(HEADER + b"TSInfo\x00", (HOST, PORT))
    data = recv_full(sock)
    # challenge 响应: type 0x41 'A' + 4字节 challenge
    if len(data) > 4 and data[4:5] == b"A":
        challenge = data[5:9]
        sock.sendto(HEADER + b"TSInfo\x00" + challenge, (HOST, PORT))
        data = recv_full(sock)
    if len(data) < 6 or data[4:5] != b"I":
        raise ValueError("A2S_INFO 响应类型异常: %r" % data[:8])

    off = 5
    off += 1  # protocol version
    name, off = cstr(data, off)
    mapname, off = cstr(data, off)
    _folder, off = cstr(data, off)
    _game, off = cstr(data, off)
    appid = struct.unpack_from("<H", data, off)[0] if off + 2 <= len(data) else 0
    off += 2
    players = data[off] if off < len(data) else 0
    max_players = data[off + 1] if off + 1 < len(data) else 0
    bots = data[off + 2] if off + 2 < len(data) else 0
    dedicated = data[off + 3] if off + 3 < len(data) else 0
    off += 5
    os_type = data[off] if off < len(data) else 0
    off += 1
    visibility = data[off] if off < len(data) else 0
    off += 1
    vacuum = data[off] if off < len(data) else 0
    off += 1
    version, off = cstr(data, off)
    return {
        "name": name,
        "map": mapname,
        "appid": appid,
        "players": players,
        "max_players": max_players,
        "bots": bots,
        "vacuum": bool(vacuum),
        "version": version,
    }


def query_players(sock):
    """A2S_PLAYER：当前玩家列表（score=存活时长/分数）。"""
    sock.sendto(HEADER + b"\x55" + b"\xff\xff\xff\xff", (HOST, PORT))
    data = recv_full(sock)
    if len(data) > 4 and data[4:5] == b"A":
        challenge = data[5:9]
        sock.sendto(HEADER + b"\x55" + challenge, (HOST, PORT))
        data = recv_full(sock)
    if len(data) < 6 or data[4:5] != b"D":
        raise ValueError("A2S_PLAYER 响应类型异常: %r" % data[:8])

    count = data[5]
    off = 6
    players = []
    for _ in range(count):
        off += 1  # player index
        pname, off = cstr(data, off)
        score = struct.unpack_from("<i", data, off)[0] if off + 4 <= len(data) else 0
        off += 4
        duration = struct.unpack_from("<f", data, off)[0] if off + 4 <= len(data) else 0
        off += 4
        players.append({"name": pname, "score": score, "duration": round(duration, 1)})
    return players


def main():
    result = {
        "host": HOST,
        "port": PORT,
        "queried_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "queried_at_cst": datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S CST"),
        "ok": False,
    }
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(TIMEOUT)
    try:
        info = query_info(sock)
        result["info"] = info
        try:
            result["players"] = query_players(sock)
        except Exception as pe:
            result["players"] = []
            result["players_error"] = str(pe)
        result["ok"] = True
    except Exception as e:
        result["error"] = "%s: %s" % (type(e).__name__, e)
    finally:
        sock.close()

    with open("result.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    # 供 workflow 日志解析的固定标记
    print("===A2S_RESULT_BEGIN===")
    print(json.dumps(result, ensure_ascii=False))
    print("===A2S_RESULT_END===")
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
