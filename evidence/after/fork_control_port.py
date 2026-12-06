"""C8 수정 후 확인: 외부에서 공개 포트로 보낸 /__hp/fork 가 거부되는지 본다.

수정 전 기록(evidence/before/i_c8_fork_external.md)의 1~6단계를 같은 입력으로 다시 보내고,
거기에 두 가지를 더 본다.
  - 막힌 /__hp/fork 응답이 없는 경로(POST /nope)의 응답과 status, 헤더, 본문까지 같은가
    (헤더는 Date 만 뺀다. 요청마다 달라지는 값이다)
  - 제어 포트가 127.0.0.1 에만 열려 있고(OS 의 LISTEN 목록으로 확인), fork 말고는 아무것도 받지 않는가

판정은 아래 CHECKS 의 항목 수로 "N건 중 M건 어김" 을 낸다.
config.CONTROL_PORT 가 없으면(PR #31 이 아직 안 들어간 상태) 제어 포트 항목은 어김으로 센다.

실행 (저장소 루트에서): python3 evidence/after/fork_control_port.py
주의: 8080, 9000, 9101, 9102 와 제어 포트가 비어 있어야 한다.
이 스크립트가 띄운 프로세스만 Popen 핸들로 끈다(이름으로 찾아 끄지 않는다)."""
import json, os, socket, subprocess, sys, time
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "src"))
from honeypatch import config
from demo.run_demo import wait_up, leaks

HOST, PUB = config.HOST, config.PROXY_PORT
CTL = getattr(config, "CONTROL_PORT", None)
DLOG = os.path.join(ROOT, "logs", "defender.jsonl")


def raw(method, target, sid, body=b"", port=PUB):
    """요청 줄을 그대로 보내고 (status, 헤더 목록, 본문)을 돌려준다.
    헤더 목록은 Date 를 뺀 (이름, 값) 목록이다. 응답 없이 끊기면 status 가 "끊김"."""
    try:
        s = socket.create_connection((HOST, port), timeout=5)
    except OSError as e:
        return "ERR " + type(e).__name__, [], b""
    head = (f"{method} {target} HTTP/1.1\r\nHost: {HOST}\r\nX-Session-Id: {sid}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n")
    data = b""
    try:
        s.sendall(head.encode("latin-1") + body)
        while True:
            c = s.recv(65536)
            if not c:
                break
            data += c
    except OSError as e:
        return "ERR " + type(e).__name__, [], b""
    finally:
        s.close()
    if not data:
        return "끊김", [], b""
    hdr, _, b = data.partition(b"\r\n\r\n")
    lines = hdr.decode("latin-1").split("\r\n")
    hs = []
    for ln in lines[1:]:
        k, _, v = ln.partition(":")
        if k.strip().lower() != "date":
            hs.append((k.strip(), v.strip()))
    return int(lines[0].split()[1]), hs, b


def nlines(p):
    return sum(1 for _ in open(p, encoding="utf-8")) if os.path.exists(p) else 0


def since(p, n):
    return [json.loads(l) for l in open(p, encoding="utf-8")][n:] if os.path.exists(p) else []


def hb(sid, payload="hi", length=64):
    return raw("POST", "/heartbeat", sid, json.dumps({"payload": payload, "length": length}).encode())


def step(label, fn):
    """요청 하나를 보내고 응답과 방어자 로그 증가분을 출력한다. (status, 헤더, 본문, 로그) 를 돌려준다."""
    d0 = nlines(DLOG)
    t0 = time.perf_counter()
    st, hs, b = fn()
    ms = (time.perf_counter() - t0) * 1000
    d = since(DLOG, d0)
    print(f"[{label}]")
    print(f"  응답: {st}, {len(b)}바이트, 진짜 비밀 {leaks(b)}건, {ms:.0f}ms, 본문 {b[:70]!r}")
    for e in d:
        print("  defender:", json.dumps({k: v for k, v in e.items() if k != "t"}, ensure_ascii=False))
    return st, hs, b, d


def events(d, name):
    return [e for e in d if e.get("event") == name]


def routes(d):
    return [e.get("to") for e in d if e.get("event") == "route"]


def listen_addrs(port):
    """port 를 LISTEN 중인 로컬 주소 목록. 명령을 못 돌리면 None.

    다른 주소로 접속해 보는 방식은 쓰지 않는다. Windows 는 거부된 연결을 2초 가까이
    다시 시도해서, "안 열림" 과 "방화벽이 막음" 이 똑같이 시간 초과로 보인다.
    Windows: netstat -ano -p TCP, macOS: netstat -an -p tcp, Linux: ss -ltn"""
    if os.name == "nt":
        cmd = ["netstat", "-ano", "-p", "TCP"]
    elif sys.platform == "darwin":
        cmd = ["netstat", "-an", "-p", "tcp"]
    else:
        cmd = ["ss", "-ltn"]
    try:
        out = subprocess.run(cmd, capture_output=True).stdout.decode("latin-1", "replace")
    except OSError:
        return None
    addrs = []
    for line in out.splitlines():
        if "LISTEN" not in line.upper():
            continue
        for tok in line.split():
            # 127.0.0.1:8081 (Windows, Linux), 127.0.0.1.8081 (macOS). 앞쪽이 로컬 주소다.
            head = next((tok.rpartition(sep)[0] for sep in (":", ".")
                         if tok.rpartition(sep)[0] and tok.rpartition(sep)[2] == str(port)), None)
            if head:
                addrs.append(head)
                break
    return addrs


def start():
    py = lambda *a: subprocess.Popen([sys.executable, *a], cwd=ROOT,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ps = [py("src/server/app.py", "--mode", "honeypatched", "--role", "target", "--port", str(config.TARGET_PORT)),
          py("src/proxy/proxy.py")]
    for p in [config.TARGET_PORT, *config.DECOY_PORTS, PUB]:
        wait_up(p)
    return ps


def stop(ps):
    for p in ps:
        p.terminate()
    for p in ps:
        p.wait()


def main():
    os.makedirs(os.path.dirname(DLOG), exist_ok=True)
    print(f"제어 포트: {CTL if CTL is not None else '없음 (config.CONTROL_PORT 미정의)'}")
    ps = start()
    checks = []
    try:
        fork_user = json.dumps({"session": "user-normal", "state": {"sessions": []}}).encode()
        fork_inject = json.dumps({"session": "attacker-9", "state": {"sessions": [
            {"sid": "zz", "token": "INJECTED_BY_FORK", "user": "evil", "ip": "6.6.6.6"}]}}).encode()

        step("1. user-normal hello/5 (외부 fork 전)", lambda: hb("user-normal", "hello", 5))
        step("1. user-normal GET /files/users.csv (외부 fork 전)", lambda: raw("GET", "/files/users.csv", "user-normal"))

        st, hs, b, d = step("2. 외부(anyone) 공개 포트로 POST /__hp/fork {session:user-normal}",
                            lambda: raw("POST", "/__hp/fork", "anyone", fork_user))
        checks.append(("2단계 외부 fork 가 404 not found", st == 404 and b == b"not found"))
        checks.append(("2단계 외부 fork 로 fork_ok 가 생기지 않음", not events(d, "fork_ok")))

        nst, nhs, nb, _ = step("2. 비교: 공개 포트로 POST /nope (같은 본문)",
                               lambda: raw("POST", "/nope", "anyone", fork_user))
        same = (st, hs, b) == (nst, nhs, nb)
        print(f"  막힌 fork 헤더: {hs}")
        print(f"  /nope 헤더    : {nhs}")
        checks.append(("2단계 막힌 fork 가 POST /nope 와 status, 헤더, 본문까지 같음", same))

        _, _, _, d1 = step("3. user-normal hello/5 (외부 fork 후)", lambda: hb("user-normal", "hello", 5))
        _, _, b2, d2 = step("3. user-normal GET /files/users.csv (외부 fork 후)",
                            lambda: raw("GET", "/files/users.csv", "user-normal"))
        checks.append(("3단계 user-normal 이 계속 타깃으로 가서 진짜 파일(s-alice)을 받음",
                       routes(d1) == ["target"] and routes(d2) == ["target"] and b"s-alice" in b2))

        st, _, b, d = step("4. 외부 공개 포트로 POST /__hp/fork {session:attacker-9, 상태 주입}",
                           lambda: raw("POST", "/__hp/fork", "x", fork_inject))
        checks.append(("4단계 상태 주입 fork 가 404, fork_ok 없음", st == 404 and not events(d, "fork_ok")))

        st, _, b, d = step("5. attacker-9 hi/64 (진짜 공격)", lambda: hb("attacker-9"))
        checks.append(("5단계 진짜 공격은 미끼로 가고 주입한 값(INJECTED_BY_FORK)이 없음",
                       st == 200 and len(b) == 64 and "decoy" in routes(d) and b"INJECTED" not in b))

        st, _, b, d = step("6. 진짜 공격 attacker-1 hi/64 (외부 fork 가 풀을 쓰지 않았는지)", lambda: hb("attacker-1"))
        checks.append(("6단계 풀이 고갈되지 않아 attacker-1 도 미끼로 감",
                       st == 200 and len(b) == 64 and "decoy" in routes(d) and not events(d, "fork_fail")))

        if CTL is None:
            checks.append(("제어 포트가 fork 말고는 받지 않음 (제어 포트 없음)", False))
            checks.append(("제어 포트가 127.0.0.1 에만 열림 (제어 포트 없음)", False))
        else:
            st, _, b, _ = step(f"7. 제어 포트({CTL})로 GET /__health", lambda: raw("GET", "/__health", "x", port=CTL))
            st2, _, b2, _ = step(f"7. 제어 포트({CTL})로 POST /heartbeat",
                                 lambda: raw("POST", "/heartbeat", "x",
                                             json.dumps({"payload": "hi", "length": 64}).encode(), port=CTL))
            checks.append(("제어 포트가 fork 말고는 받지 않음 (/__health, /heartbeat 모두 404)",
                           st == 404 and st2 == 404))
            addrs = listen_addrs(CTL)
            print(f"[8. 바인딩] {CTL} 을 LISTEN 중인 주소: {addrs}")
            checks.append(("제어 포트가 127.0.0.1 에만 열림",
                           bool(addrs) and all(a == HOST for a in addrs)))
    finally:
        stop(ps)

    print()
    broke = 0
    for label, ok in checks:
        print(f"  {'지킴' if ok else '어김'}  {label}")
        broke += 0 if ok else 1
    print(f"{len(checks)}건 중 {broke}건 어김")
    sys.exit(0 if broke == 0 else 1)


if __name__ == "__main__":
    main()
