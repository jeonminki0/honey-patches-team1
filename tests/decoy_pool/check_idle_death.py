"""놀고 있던(풀에 있던) 미끼가 죽은 뒤의 동작 확인 (반례 C11, Issue #28).

순서
  1. 타깃(honeypatched)을 띄우고, 프록시(공개 포트·제어 포트)와 미끼 풀은 이 프로세스 안에서 띄운다
     (check_release.py처럼 proxy·pool을 import해서 풀 내부 상태를 볼 수 있게 한다).
  2. 기준 공격 1회(fork 포함 응답 시간 측정) → 그 미끼는 release로 되돌림.
  3. 풀 맨 앞(다음에 배정될) 미끼를 죽인다. 풀에는 알리지 않는다.
     죽이는 방법: launcher의 stdin 파이프를 닫는다 → launcher가 미끼(server/app.py)를 끄고 스스로 끝난다.
     운영체제 명령 없이 Windows·macOS·Linux에서 똑같이 동작한다.
  4. 곧바로 새 공격자가 공격 → 응답, fork 성공 여부, 응답 시간.
  5. 잠시 뒤 풀이 원래 크기로 돌아왔는지, 죽은 포트가 다시 떴는지, 다음 공격자도 미끼로 가는지, 정상 사용자는 영향이 없는지.
판정 기준(수정 후 기대)
  - 미끼가 죽은 직후의 공격도 200·fork_ok·진짜 비밀 0 (죽은 포트를 내주지 않음)
  - 그 공격의 응답 시간이 기준 공격 + 300ms 안 (요청 처리 중에 미끼를 새로 띄우지 않음, 원논문 7절 시간 탐지)
  - 5초 안에 죽은 포트가 새 pid로 다시 떠서 풀에 돌아옴 (풀 크기 회복)
  - 풀 크기만큼의 공격자가 모두 미끼로 감(fork_fail 없음), 정상 사용자는 200 hello
실행 (저장소 루트에서): python tests/decoy_pool/check_idle_death.py
주의: 8080·8081·9000·미끼 포트가 비어 있어야 한다. 이 스크립트가 띄운 프로세스만 핸들로 끈다."""
import json, os, socket, subprocess, sys, threading, time, urllib.request
from http.server import ThreadingHTTPServer
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src", "proxy"))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "src"))
import proxy, pool                         # proxy.dlog → logs/defender.jsonl
from honeypatch import config

HOST = config.HOST
CTL = getattr(config, "CONTROL_PORT", None)
LOG = os.path.join(ROOT, "logs", "defender.jsonl")
SECRETS = [s.encode() for s in config.real_secrets()]
RECOVER_WAIT = 5.0                         # 죽은 포트가 풀에 돌아오기를 기다리는 시간(초)
TIME_SLACK = 0.3                           # 기준 공격보다 이만큼 넘게 느리면 FAIL(초)
results = []

def check(name, ok, detail=""):
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))

def busy(port):
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex((HOST, port)) == 0

def log_since(n):
    if not os.path.exists(LOG):
        return []
    with open(LOG, encoding="utf-8") as f:
        return [json.loads(l) for l in f.read().splitlines()[n:] if l.strip()]

def log_len():
    return len(log_since(0))

def attack(sid, payload="hi", length=64):
    """공개 포트로 heartbeat를 보내고 (status, body, 초)를 돌려준다."""
    req = urllib.request.Request(f"http://{HOST}:{config.PROXY_PORT}/heartbeat",
                                 json.dumps({"payload": payload, "length": length}).encode(),
                                 {"X-Session-Id": sid, "Content-Type": "application/json"}, method="POST")
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            st, body = r.status, r.read()
    except urllib.error.HTTPError as e:
        st, body = e.code, e.read()
    except Exception as e:
        st, body = type(e).__name__, b""
    return st, body, time.perf_counter() - t

def leaks(body):
    return sum(body.count(s) for s in SECRETS)

def health(port):
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/__health", timeout=1) as r:
            return r.status == 200
    except Exception:
        return False

def kill_idle_decoy(port):
    """풀에 알리지 않고 미끼를 죽인다: launcher의 stdin을 닫으면 launcher가 미끼를 끄고 끝난다."""
    proc = pool.PROCS[port]
    proc.stdin.close()
    proc.wait(timeout=10)
    deadline = time.time() + 5
    while busy(port) and time.time() < deadline:
        time.sleep(0.05)
    return proc.pid

def main():
    ports = [config.PROXY_PORT, config.TARGET_PORT, *config.DECOY_PORTS] + ([CTL] if CTL else [])
    used = [p for p in ports if busy(p)]
    if used:
        sys.exit(f"[중단] 포트가 이미 사용 중: {used}")
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    n0 = log_len()
    target = subprocess.Popen([sys.executable, "src/server/app.py", "--mode", "honeypatched", "--role", "target",
                               "--port", str(config.TARGET_PORT)], cwd=ROOT,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    servers = []
    pool.init(log=proxy.dlog)
    pool.start_all()
    try:
        if CTL:
            servers.append(ThreadingHTTPServer((HOST, CTL), proxy.Control))
        servers.append(ThreadingHTTPServer((HOST, config.PROXY_PORT), proxy.H))
        for s in servers:
            threading.Thread(target=s.serve_forever, daemon=True).start()
        for p in [config.TARGET_PORT, *config.DECOY_PORTS]:
            deadline = time.time() + 10
            while not health(p) and time.time() < deadline:
                time.sleep(0.1)
        print(f"기동: 타깃 pid {target.pid}, 미끼 launcher pid { {p: pool.PROCS[p].pid for p in config.DECOY_PORTS} }")

        # 2. 기준 공격: 정상 상태에서 fork 포함 응답 시간
        st, body, base = attack("idle-base")
        print(f"기준 공격: {st}, {len(body)}B, {base * 1000:.0f}ms")
        pinned = proxy.PINNED.pop("idle-base", None)
        proxy.LAST_SEEN.pop("idle-base", None)
        if pinned:
            pool.release(pinned, reason="check")
        print(f"풀(기준 공격 뒤 되돌림): {pool.AVAILABLE}")

        # 3. 다음에 배정될 미끼를 죽인다
        victim = pool.AVAILABLE[0]
        dead_pid = kill_idle_decoy(victim)
        print(f"미끼 {victim} 종료 (launcher pid {dead_pid} 끝남). 풀이 보는 목록: {pool.AVAILABLE}")

        # 4. 곧바로 공격
        n1 = log_len()
        st, body, dt = attack("idle-attacker-1")
        ev = log_since(n1)
        forks = [e for e in ev if e["event"] in ("fork_ok", "fork_fail")]
        print(f"공격 1: {st}, {len(body)}B, {dt * 1000:.0f}ms, 진짜 비밀 {leaks(body)}, 로그 {[(e['event'], e.get('decoy') or e.get('reason')) for e in forks]}")
        check("미끼가 죽은 직후의 공격도 살아 있는 미끼로 (200, fork_ok, 죽은 포트 아님, 진짜 비밀 0)",
              st == 200 and leaks(body) == 0
              and any(e["event"] == "fork_ok" and e.get("decoy") != victim for e in forks),
              f"status {st}")
        check(f"응답 시간이 기준 + {int(TIME_SLACK * 1000)}ms 안", dt <= base + TIME_SLACK,
              f"{dt * 1000:.0f}ms, 기준 {base * 1000:.0f}ms")

        # 5. 풀 회복
        deadline = time.time() + RECOVER_WAIT
        while time.time() < deadline and not (victim in pool.AVAILABLE and health(victim)):
            time.sleep(0.1)
        new_pid = pool.PROCS[victim].pid if victim in pool.PROCS else None
        print(f"{RECOVER_WAIT:.0f}초 안 회복 확인: 풀 {pool.AVAILABLE}, {victim} pid {dead_pid} -> {new_pid}, /__health {health(victim)}")
        check(f"죽은 포트가 {RECOVER_WAIT:.0f}초 안에 새 프로세스로 풀에 돌아옴",
              victim in pool.AVAILABLE and health(victim) and new_pid != dead_pid)

        # 풀 크기 확인: 공격 1의 미끼도 되돌린 뒤, 새 공격자 N명이 모두 미끼를 받아야 한다
        p1 = proxy.PINNED.pop("idle-attacker-1", None)
        proxy.LAST_SEEN.pop("idle-attacker-1", None)
        if p1:
            pool.release(p1, reason="check")
        oks = []
        for i in range(1, len(config.DECOY_PORTS) + 1):
            n2 = log_len()
            st, body, dt2 = attack(f"idle-cap-{i}")
            forks2 = [e for e in log_since(n2) if e["event"] in ("fork_ok", "fork_fail")]
            print(f"풀 크기 확인 {i}: {st}, {len(body)}B, {dt2 * 1000:.0f}ms, 로그 {[(e['event'], e.get('decoy') or e.get('reason')) for e in forks2]}")
            oks.append(st == 200 and any(e["event"] == "fork_ok" for e in forks2))
        check(f"새 공격자 {len(config.DECOY_PORTS)}명(풀 크기)이 모두 미끼를 받음", all(oks))

        st, body, _ = attack("user-normal", "hello", 5)
        check("정상 사용자는 영향 없음 (200 hello)", st == 200 and body == b"hello")
    finally:
        for s in servers:
            s.shutdown()
            s.server_close()
        pool.stop_all()
        target.terminate()
        target.wait(timeout=10)
        events = [e["event"] for e in log_since(n0)]
        print("defender.jsonl 이벤트:", {e: events.count(e) for e in dict.fromkeys(events)})
    left = [p for p in ports if busy(p)]
    print(f"종료 후 점유 포트: {left or '없음'}")
    print(f"\n{sum(results)}/{len(results)} 통과")
    sys.exit(0 if all(results) and not left else 1)

if __name__ == "__main__":
    main()
