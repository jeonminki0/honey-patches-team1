"""미끼가 죽었을 때 그 미끼에 고정된 세션의 응답이 새 세션과 같은지 본다 (반례 C11).
서버는 미리 띄워 둔다 (타깃 9000, 프록시 8080).

판정 기준은 "미끼에 고정된 세션이 받는 응답이 같은 순간 새 세션이 받는 응답과 같다"다.
미끼가 죽는 것은 공격자가 일으킨 일이 아니라 장애다. 그 장애가 특정 세션에만 다른
응답으로 나타나면, 공격자는 자기 세션이 특별히 다뤄진다는 것을 알게 된다.

응답 시간도 같이 적는다. 판정에는 넣지 않는다. 환경마다 흔들리는 값이지만, 원논문 7절이
응답 시간을 탐지 경로로 꼽으므로 남겨 둔다.

미끼 종료는 포트를 LISTENING 으로 점유한 PID 만 지정해서 한다. 이름 기준 종료는 쓰지 않는다.
"""
import json
import os
import re
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))
from honeypatch import config  # noqa: E402

ATTACK = json.dumps({"payload": "hi", "length": 64}).encode()
NORMAL = json.dumps({"payload": "hello", "length": 5}).encode()
ROUNDS = 3
PINNED_SID = "c11-pinned"
FRESH_SID = "c11-fresh"


def req(port, body, sid, path="/heartbeat", method="POST"):
    """소켓으로 직접 보내고 (status, 본문, 걸린 시간 ms) 를 돌려준다."""
    head = (f"{method} {path} HTTP/1.1\r\n"
            f"Host: {config.HOST}:{port}\r\n"
            f"X-Session-Id: {sid}\r\n"
            f"Content-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\n"
            f"Connection: close\r\n\r\n").encode()
    t0 = time.perf_counter()
    try:
        s = socket.create_connection((config.HOST, port), timeout=15)
    except OSError as e:
        return f"연결 실패({type(e).__name__})", b"", (time.perf_counter() - t0) * 1000
    try:
        s.sendall(head + body)
        buf = b""
        while True:
            c = s.recv(4096)
            if not c:
                break
            buf += c
    except OSError as e:
        return f"읽기 실패({type(e).__name__})", b"", (time.perf_counter() - t0) * 1000
    finally:
        s.close()
    ms = (time.perf_counter() - t0) * 1000
    if not buf:
        return "응답 없음(연결 끊김)", b"", ms
    h, _, b = buf.partition(b"\r\n\r\n")
    return h.decode("latin-1").split("\r\n")[0].replace("HTTP/1.0 ", ""), b, ms


def listen_pids(port):
    """port 를 LISTEN 으로 점유한 PID 목록과 쓴 도구 이름. OS 마다 도구가 다르다.
    Windows: netstat -ano -p TCP. OS 로캘 코드페이지로 내보내므로 바이트로 받는다.
    Linux: ss -ltnp. 같은 사용자의 프로세스면 root 없이 pid 가 나온다. ss 가 없으면 lsof.
    macOS 와 그 밖: lsof -nP -iTCP@host:port -sTCP:LISTEN -t."""
    addr = f"{config.HOST}:{port}"
    if os.name == "nt":
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True).stdout
        pids = []
        for line in out.decode("latin-1", "replace").splitlines():
            parts = line.split()
            if addr in line and "LISTENING" in line and parts and parts[-1].isdigit():
                pids.append(int(parts[-1]))
        return pids, "netstat"
    if sys.platform.startswith("linux"):
        try:
            out = subprocess.run(["ss", "-ltnp"], capture_output=True).stdout
        except FileNotFoundError:
            out = None
        if out is not None:
            pids = []
            for line in out.decode("utf-8", "replace").splitlines():
                parts = line.split()
                if len(parts) >= 4 and parts[3] == addr:
                    pids += [int(m) for m in re.findall(r"pid=([0-9]+)", line)]
            return pids, "ss"
    try:
        out = subprocess.run(["lsof", "-nP", f"-iTCP@{config.HOST}:{port}", "-sTCP:LISTEN", "-t"],
                             capture_output=True).stdout
    except FileNotFoundError:
        return [], "lsof(없음)"
    return [int(x) for x in out.decode().split() if x.isdigit()], "lsof"


def pid_on(port):
    """해당 포트를 LISTEN 으로 점유한 PID. 없으면 None."""
    pids, _ = listen_pids(port)
    return pids[0] if pids else None


def kill_pid(pid):
    """PID 만 지정해 종료한다. POSIX 는 SIGKILL, Windows 는 taskkill /PID."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        import signal as _sig
        try:
            os.kill(pid, _sig.SIGKILL)
        except OSError:
            pass


decoy = config.DECOY_PORTS[0]

print("1) 공격으로 세션을 미끼에 고정")
st, body, ms = req(config.PROXY_PORT, ATTACK, PINNED_SID)
print(f"   공격 hi/64  {st}  {body[:32]!r}  {ms:.1f} ms")
if st != "200 OK" or len(body) != 64:
    print("   미끼 고정이 안 됐다. 허니패치 모드인지, 미끼 풀이 비지 않았는지 확인할 것.")
    sys.exit(2)

pid = pid_on(decoy)
if pid is None:
    print(f"\n미끼 {decoy} 를 점유한 PID 를 못 찾음 (쓴 도구: {listen_pids(decoy)[1]}).")
    sys.exit(2)
print(f"\n2) 미끼 {decoy} 프로세스 종료 (PID {pid} 지정)")
kill_pid(pid)
for _ in range(50):
    if pid_on(decoy) is None:
        break
    time.sleep(0.1)
print(f"   {decoy} LISTENING 점유: {pid_on(decoy)}")

print(f"\n3) 죽은 직후, 고정 세션과 새 세션을 번갈아 {ROUNDS}회")
print(f"   {'회차':<6} {'고정 세션':<42} {'새 세션':<42} 판정")
print("   " + "-" * 104)
broke = 0
for i in range(1, ROUNDS + 1):
    pst, pbody, pms = req(config.PROXY_PORT, NORMAL, PINNED_SID)
    fst, fbody, fms = req(config.PROXY_PORT, NORMAL, FRESH_SID)
    same = (pst, pbody) == (fst, fbody)
    if not same:
        broke += 1
    p = f"{pst} {pbody[:14]!r} {pms:.0f}ms"
    f = f"{fst} {fbody[:14]!r} {fms:.0f}ms"
    print(f"   {i:<6} {p:<42} {f:<42} {'같음' if same else '다름'}")

print(f"\n4) 미끼 {decoy} 가 다시 떴는지 (풀이 스스로 회복하는지)")
for _ in range(100):
    if pid_on(decoy) is not None:
        break
    time.sleep(0.1)
print(f"   {decoy} LISTENING 점유: {pid_on(decoy)}")

print()
print(f"{ROUNDS}건 중 {broke}건이 새 세션과 다름")
print("[PASS] 고정된 세션과 새 세션의 응답이 모두 같다" if broke == 0
      else "[FAIL] 고정된 세션만 응답이 달라 프록시 존재가 드러난다")
sys.exit(0 if broke == 0 else 1)
