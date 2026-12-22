#!/usr/bin/env python3
"""在 GitHub Actions runner 上测试 TCP 版 A2S 查询（多种格式）"""
import socket, struct, json, sys
from datetime import datetime, timezone, timedelta

HOST="205.178.182.27"; PORT=27015
variants = [
    ("len+FF+TSInfo", struct.pack("<I", 15) + b"\xff\xff\xff\xffTSInfo\x00"),
    ("len+TSInfo",    struct.pack("<I", 7)  + b"TSInfo\x00"),
    ("FF+TSInfo",     b"\xff\xff\xff\xffTSInfo\x00"),
    ("TSInfo",        b"TSInfo\x00"),
    ("len+A2S_PLAYER",struct.pack("<I", 9)  + b"\xff\xff\xff\xff\x55\xff\xff\xff\xff"),
]
results={}
for label, payload in variants:
    s=socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(6)
    try:
        s.connect((HOST, PORT))
        s.sendall(payload)
        data=s.recv(4096)
        results[label]={"ok":True,"len":len(data),"hex":data[:60].hex(),"repr":repr(data[:80])}
    except Exception as e:
        results[label]={"ok":False,"error":"%s: %s"%(type(e).__name__,e)}
    finally:
        s.close()

out={"queried_at_cst":datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S CST"),"tcp_variants":results}
with open("tcp_result.json","w") as f: json.dump(out,f,ensure_ascii=False,indent=2)
print(json.dumps(out,ensure_ascii=False,indent=2))
