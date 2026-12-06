"""진짜 공격(hi/64, fork 포함)과 정상 요청(hello/5)의 응답 시간을 잰다 (반례 C8 보조 측정).

C8 수정은 fork 를 공개 포트 대신 제어 포트로 받게 한다. 그 때문에 fork 가 느려지면
공격 응답 시간이 달라져 원논문 7절의 응답 시간 탐지 경로가 생기므로, 수정 전후에
이 스크립트를 각각 돌려 중앙값과 범위를 비교했다(evidence/after/l_c8_fork_control_port.md).

미끼 풀이 2개라 한 번 띄울 때 서로 다른 세션으로 공격 2건을 보내고 끈다. ROUNDS 번 되풀이한다.
기본 15번이라 공격과 정상 요청이 각각 30건이다(14주차 계획의 조건당 30회).
첫 연결 비용을 빼려고 띄울 때마다 정상 요청을 한 번 먼저 보내고, 그 값은 세지 않는다.
타깃과 프록시를 이 스크립트가 띄우므로 HP_REDACTION 같은 환경 변수는 그대로 물려받는다.
켬과 끔을 번갈아 돌리는 것은 이 스크립트가 하지 않는다. 조건마다 따로 실행한다.

실행 (저장소 루트에서):
    python3 experiments/fork_timing.py                 # 15번, 공격 30건
    python3 experiments/fork_timing.py --rounds 5      # 횟수 바꾸기
    HP_REDACTION=0 python3 experiments/fork_timing.py  # redaction 끔
이 스크립트가 띄운 프로세스만 Popen 핸들로 끈다."""
import argparse, json, os, socket, statistics, subprocess, sys, time
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "src"))
from honeypatch import config
from demo.run_demo import wait_up

ROUNDS = 15


def req(sid, payload, length):
    """POST /heartbeat 한 건. (status, 걸린 ms)."""
    body = json.dumps({"payload": payload, "length": length}).encode()
    head = (f"POST /heartbeat HTTP/1.1\r\nHost: {config.HOST}\r\nX-Session-Id: {sid}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n")
    t0 = time.perf_counter()
    s = socket.create_connection((config.HOST, config.PROXY_PORT), timeout=10)
    s.sendall(head.encode() + body)
    data = b""
    while True:
        c = s.recv(65536)
        if not c:
            break
        data += c
    s.close()
    return int(data.split()[1]), (time.perf_counter() - t0) * 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=ROUNDS)
    rounds = ap.parse_args().rounds
    print(f"제어 포트: {getattr(config, 'CONTROL_PORT', None)}, "
          f"redaction: {'켬' if getattr(config, 'REDACTION', True) else '끔'}, 반복: {rounds}번")
    atk, nor = [], []
    for r in range(rounds):
        py = lambda *a: subprocess.Popen([sys.executable, *a], cwd=ROOT,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ps = [py("src/server/app.py", "--mode", "honeypatched", "--role", "target", "--port", str(config.TARGET_PORT)),
              py("src/proxy/proxy.py")]
        try:
            for p in [config.TARGET_PORT, *config.DECOY_PORTS, config.PROXY_PORT]:
                wait_up(p)
            req(f"warm-{r}", "hello", 5)
            for i in range(2):
                st, ms = req(f"atk-{r}-{i}", "hi", 64)
                if st != 200:
                    sys.exit(f"공격 응답이 200 이 아님: {st} (fork 가 실패했을 수 있음)")
                atk.append(ms)
                _, ms = req(f"nor-{r}-{i}", "hello", 5)
                nor.append(ms)
        finally:
            for p in ps:
                p.terminate()
            for p in ps:
                p.wait()
        time.sleep(0.5)
    med = statistics.median
    print(f"공격(fork 포함) {len(atk)}건: 중앙값 {med(atk):.0f}ms, 범위 {min(atk):.0f}~{max(atk):.0f}ms")
    print(f"정상 {len(nor)}건: 중앙값 {med(nor):.0f}ms, 범위 {min(nor):.0f}~{max(nor):.0f}ms")
    print(f"공격 값(ms): {[round(x) for x in atk]}")


if __name__ == "__main__":
    main()
