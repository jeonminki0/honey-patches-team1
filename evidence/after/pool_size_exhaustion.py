"""미끼 풀 크기에 따른 고갈 시점 측정 (반례 C6 분류 정정, Issue #15).

풀 크기 N마다 서로 다른 세션의 공격자 N+1명이 차례로 진짜 공격(hi/64)을 보내,
몇 번째 공격자부터 fork가 실패해 원래 패치 동작(400)을 받는지 본다. 고갈 전후로 정상 사용자도 확인한다.

honeypatch/config.py(이현우 담당)는 고치지 않는다. 실행할 때마다 저장소의 실행 파일
(honeypatch/, server/, proxy/, data/, decoy_template/)을 임시 폴더에 복사하고, 그 복사본의
config.py에서 DECOY_PORTS 한 줄만 바꿔 타깃과 프록시를 띄운다. 끝나면 임시 폴더를 지운다.

실행 (저장소 루트에서):
    python3 evidence/after/pool_size_exhaustion.py              # 풀 2, 4, 8
    python3 evidence/after/pool_size_exhaustion.py --sizes 2 16 # 크기 바꾸기
주의: 8080·제어 포트·9000과 미끼 포트(9101부터 풀 크기만큼)가 비어 있어야 한다.
이 스크립트가 띄운 프로세스만 Popen 핸들(PID)로 끈다(이름으로 찾아 끄지 않는다)."""
import argparse, json, os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.request
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from honeypatch import config

HOST = config.HOST
CTL = getattr(config, "CONTROL_PORT", None)
SECRETS = [s.encode() for s in config.real_secrets()]
COPY_DIRS = ["honeypatch", "server", "proxy", "data", "decoy_template"]
FIRST_DECOY = 9101


def busy(port):
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex((HOST, port)) == 0


def up(port, path="/__health", tries=100):
    for _ in range(tries):
        try:
            urllib.request.urlopen(f"http://{HOST}:{port}{path}", timeout=0.5)
            return True
        except urllib.error.HTTPError:
            return True
        except Exception:
            time.sleep(0.1)
    return False


def request(sid, path="/heartbeat", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://{HOST}:{config.PROXY_PORT}{path}", data,
                                 {"X-Session-Id": sid, "Content-Type": "application/json"},
                                 method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def leaks(body):
    return sum(body.count(s) for s in SECRETS)


def make_copy(ports):
    """실행에 필요한 디렉터리만 임시 폴더에 복사하고 DECOY_PORTS만 바꾼다."""
    tmp = tempfile.mkdtemp(prefix="hp_pool_")
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for d in COPY_DIRS:
        shutil.copytree(os.path.join(ROOT, d), os.path.join(tmp, d), ignore=ignore)
    cfg = os.path.join(tmp, "honeypatch", "config.py")
    with open(cfg, encoding="utf-8") as f:
        text = f.read()
    new, n = re.subn(r"^DECOY_PORTS = \[.*?\]", f"DECOY_PORTS = {ports}", text, count=1, flags=re.M)
    if n != 1:
        raise RuntimeError("config.py에서 DECOY_PORTS 줄을 찾지 못함")
    with open(cfg, "w", encoding="utf-8") as f:
        f.write(new)
    return tmp


def run(n):
    ports = [FIRST_DECOY + i for i in range(n)]
    need = [config.PROXY_PORT, config.TARGET_PORT, *ports] + ([CTL] if CTL else [])
    used = [p for p in need if busy(p)]
    if used:
        raise RuntimeError(f"포트가 이미 사용 중: {used}")
    tmp = make_copy(ports)
    log = os.path.join(tmp, "logs", "defender.jsonl")
    os.makedirs(os.path.dirname(log), exist_ok=True)
    events = lambda: [json.loads(l) for l in open(log, encoding="utf-8")] if os.path.exists(log) else []
    procs = []
    row = {"n": n, "attackers": [], "first_400": None}
    try:
        procs.append(subprocess.Popen([sys.executable, "server/app.py", "--mode", "honeypatched", "--role", "target",
                                       "--port", str(config.TARGET_PORT)], cwd=tmp,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        up(config.TARGET_PORT)
        procs.append(subprocess.Popen([sys.executable, "proxy/proxy.py"], cwd=tmp,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        up(config.PROXY_PORT, "/nope")
        row["decoys_up"] = all(up(p) for p in ports)
        row["pids"] = {"target": procs[0].pid, "proxy": procs[1].pid}
        st, body = request("user-normal", body={"payload": "hello", "length": 5})
        row["normal_before"] = (st, body)
        for i in range(1, n + 2):
            k = len(events())
            st, body = request(f"attacker-{i}", body={"payload": "hi", "length": 64})
            time.sleep(0.2)
            ev = events()[k:]
            fork = [e for e in ev if e["event"] in ("fork_ok", "fork_fail")]
            fork_txt = (f"fork_ok {fork[0]['decoy']}" if fork and fork[0]["event"] == "fork_ok"
                        else f"fork_fail ({fork[0].get('reason')})" if fork else "-")
            row["attackers"].append((i, st, len(body), leaks(body), fork_txt))
            if st == 400 and row["first_400"] is None:
                row["first_400"] = i
        row["normal_after"] = request("user-normal", body={"payload": "hello", "length": 5})
        st, body = request("user-normal", path="/files/users.csv")
        row["normal_file"] = (st, b"s-alice" in body)
    finally:
        for p in reversed(procs):
            p.terminate()
            try:
                p.wait(timeout=20)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        shutil.rmtree(tmp, ignore_errors=True)
    deadline = time.time() + 5
    while time.time() < deadline and any(busy(p) for p in need):
        time.sleep(0.1)
    row["left"] = [p for p in need if busy(p)]
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", type=int, nargs="+", default=[2, 4, 8])
    a = ap.parse_args()
    rows = []
    for n in a.sizes:
        r = run(n)
        rows.append(r)
        print(f"## 풀 {n}: 미끼 {FIRST_DECOY}~{FIRST_DECOY + n - 1}, 기동 {'완료' if r['decoys_up'] else '실패'}, "
              f"PID target={r['pids']['target']} proxy={r['pids']['proxy']}")
        print(f"   정상(공격 전) hello/5: {r['normal_before'][0]} {r['normal_before'][1]!r}")
        for i, st, ln, lk, fk in r["attackers"]:
            print(f"   attacker-{i}: {st}, {ln}B, 진짜 비밀 {lk}, {fk}")
        print(f"   정상(고갈 후) hello/5: {r['normal_after'][0]} {r['normal_after'][1]!r}, "
              f"users.csv {r['normal_file'][0]} (진짜 파일 s-alice: {r['normal_file'][1]})")
        print(f"   처음 400을 받은 공격자: {r['first_400']}번째, 종료 후 점유 포트: {r['left'] or '없음'}")
    print("\n| 풀 크기 | 미끼로 간 공격자 | 처음 400을 받은 공격자 | 공격자 진짜 비밀 | 정상 사용자(고갈 후) |")
    print("|---|---|---|---|---|")
    ok = True
    for r in rows:
        decoyed = sum(1 for _, st, *_ in r["attackers"] if st == 200)
        secret = sum(lk for *_, lk, _ in r["attackers"])
        normal = r["normal_after"][0] == 200 and r["normal_after"][1] == b"hello" and r["normal_file"] == (200, True)
        print(f"| {r['n']} | {decoyed}명 | {r['first_400']}번째 | {secret} | {'200 hello, 진짜 파일' if normal else '이상'} |")
        ok = ok and r["first_400"] == r["n"] + 1 and secret == 0 and normal and not r["left"]
    print("\n[PASS] 고갈 시점이 풀 크기+1번째, 비밀 노출 0, 정상 사용자 영향 없음" if ok
          else "\n[FAIL] 위 표 확인")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
