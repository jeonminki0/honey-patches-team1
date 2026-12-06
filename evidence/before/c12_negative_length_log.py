"""음수 length 공격이 attacker.jsonl 에 남는지 모드별로 본다 (반례 C12, Issue #39).

모드마다 타깃과 프록시를 띄우고, 같은 실행 안에서 다음 두 요청을 보낸 뒤
logs/attacker.jsonl 이 몇 줄 늘었는지 센다.
  - 음수 길이 {"payload":"hello","length":-1}  (C1 의 공격 입력)
  - 대조 {"payload":"hi","length":64}           (양수 위반)

판정 기준은 "타깃이 위반으로 보는 입력이면 양수든 음수든 공격자 로그에 1줄 남는다"다.
미패치 모드는 타깃이 위반으로 거르지 않지만, 공격자 로그는 시도를 남기는 용도이므로 같은 기준을 쓴다.

실행 (저장소 루트에서, 8080, 8081, 9000, 9101, 9102 가 비어 있을 때):
    python3 evidence/before/c12_negative_length_log.py
이 스크립트가 띄운 프로세스만 Popen 핸들로 끈다."""
import json, os, subprocess, sys, time, urllib.request, urllib.error

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "src"))
from honeypatch import config  # noqa: E402
from demo.run_demo import wait_up  # noqa: E402

ATTACK_LOG = os.path.join(ROOT, "logs", "attacker.jsonl")
CASES = [("음수 길이 hello/-1", "hello", -1), ("대조 hi/64", "hi", 64)]


def lines():
    if not os.path.exists(ATTACK_LOG):
        return 0
    with open(ATTACK_LOG, encoding="utf-8", errors="replace") as f:
        return sum(1 for _ in f)


def req(sid, payload, length):
    body = json.dumps({"payload": payload, "length": length}).encode()
    r = urllib.request.Request(f"http://{config.HOST}:{config.PROXY_PORT}/heartbeat", data=body,
                               headers={"X-Session-Id": sid, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


broke = 0
total = 0
for mode in ["unpatched", "patched", "honeypatched"]:
    py = lambda *a: subprocess.Popen([sys.executable, *a], cwd=ROOT,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ps = [py("src/server/app.py", "--mode", mode, "--role", "target", "--port", str(config.TARGET_PORT)),
          py("src/proxy/proxy.py")]
    try:
        for p in [config.TARGET_PORT, *config.DECOY_PORTS, config.PROXY_PORT]:
            wait_up(p)
        print(f"[{mode}]")
        for i, (name, payload, length) in enumerate(CASES):
            before = lines()
            st, body = req(f"c12-{mode}-{i}", payload, length)
            time.sleep(0.3)
            added = lines() - before
            ok = added == 1
            total += 1
            broke += 0 if ok else 1
            print(f"  {'지킴' if ok else '어김'}  {name:<18} {st} {len(body):>4}B  attacker.jsonl +{added}줄")
    finally:
        for p in ps:
            p.terminate()
        for p in ps:
            p.wait()
    time.sleep(0.5)

print(f"\n{total}건 중 {broke}건 어김")
sys.exit(0 if broke == 0 else 1)
