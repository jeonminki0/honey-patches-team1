"""리버스 프록시 + 미끼 풀 관리 (원논문 3절 Reverse Proxy / LXC Controller 대응).
- 평소: 요청을 타깃으로 전달 (페이로드를 검사하지 않음)
- 타깃이 /__hp/fork 요청(제어 포트) → 미끼 acquire → 상태 restore → 세션을 미끼에 고정
- 타깃 응답에 X-HP-Forked 가 있으면 같은 요청을 미끼로 재전송(replay)
- 미끼로 간 요청, 위반 입력, 형식이 깨진 요청을 attacker.jsonl 에 기록
  (타깃 모드, 입력 길이(바이트), 응답 길이, 비밀 노출 수)
원논문과 차이: 프로세스/TCP 연결 이전 대신 '상태 복원 + 요청 재전송'."""
import argparse, http.client, json, os, signal, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from honeypatch import config
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pool                            # proxy/pool.py: 미끼 풀 acquire/release

LOG_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "logs", "defender.jsonl")
ATTACK_LOG_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "logs", "attacker.jsonl")
LOCK = threading.Lock()
PINNED = {}                            # session_id -> decoy port
TARGET_MODE = None                     # 타깃 모드(unpatched/patched/honeypatched). 첫 요청 때 읽는다
LAST_SEEN = {}                         # session_id -> 미끼에 고정된 세션의 마지막 요청 시각

# 내부 제어 포트. honeypatch/hp.py 의 hp_fork() 와 똑같은 식으로 읽는다. 한쪽만 바뀌면
# fork 가 열리지 않은 포트로 가서 허니패치가 전부 깨지므로 식을 맞춰 둔다.
CONTROL_PORT = getattr(config, "CONTROL_PORT", None)
RESTORE_TIMEOUT = 2.0                  # 타깃의 hp_fork() 대기 한도(5초)보다 짧게

def dlog(event, **kw):
    """방어자 내부 로그 (공격자 응답과 분리해 기록)."""
    rec = {"t": round(time.time(), 4), "event": event, **kw}
    with LOCK, open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")

def alog(event, **kw):
    """공격자 행위 로그. 방어자 로그와 파일을 나눠 둔다."""
    rec = {"t": round(time.time(), 4), "event": event, **kw}
    with LOCK, open(ATTACK_LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")

SECRETS = config.real_secrets()          # 진짜 비밀 문자열 (노출 여부 판정용)

def count_leaks(body):
    """응답에 진짜 비밀이 몇 개 섞였는지 센다. 비밀 값 자체는 로그에 남기지 않는다."""
    try:
        text = body.decode("latin-1")
    except Exception:
        return None
    return sum(1 for s in SECRETS if s in text)

def req_fields(raw):
    """공격자 요청에서 기록할 값만 뽑는다. 본문 전체는 남기지 않는다.

    서버(app.py)가 payload 를 encode() 한 뒤 길이를 비교하므로 바이트로 센다.
    서버가 받아들이지 못할 형식이면 over 를 계산할 수 없으니 malformed 로 남긴다."""
    if not raw:
        return {}
    out = {"body_len": len(raw)}
    try:
        msg = json.loads(raw)
        if not isinstance(msg["payload"], str):
            raise TypeError("payload 가 문자열이 아님")
        payload_len = len(msg["payload"].encode())   # 서버와 같게 바이트로 센다
        length = int(msg["length"])
    except Exception:
        # 서버가 받아들이지 못하는 입력은 종류를 가리지 않고 malformed 로 둔다.
        # length=1e999 는 OverflowError, payload 의 고립 서로게이트는
        # UnicodeEncodeError 처럼 예외 종류가 제각각이라 하나씩 나열하지 않는다.
        out["malformed"] = True
        return out
    out["payload_len"] = payload_len
    out["declared_len"] = length
    out["over"] = length - payload_len
    return out

def touch(sid):
    with LOCK:
        if sid in PINNED:
            LAST_SEEN[sid] = time.time()

def unpin(sid):
    """세션의 미끼 고정을 푼다. 이후 요청은 타깃으로 간다.

    실제로 푼 요청만 미끼 포트를 돌려받는다. 같은 세션의 요청이 동시에 들어와도
    release 가 한 번만 돌게 하려는 것이다(한쪽이 release 하는 중에 다른 쪽이
    또 부르면 같은 포트에 미끼가 둘 떠서 하나는 bind 에 실패한다)."""
    with LOCK:
        port = PINNED.pop(sid, None)
        LAST_SEEN.pop(sid, None)
    return port

def reap_idle():
    """DECOY_TIMEOUT 동안 요청이 없는 고정 세션을 풀고 미끼를 release(재생성)."""
    now = time.time()
    with LOCK:
        idle = [(s, p) for s, p in PINNED.items() if now - LAST_SEEN.get(s, now) >= config.DECOY_TIMEOUT]
        for s, _ in idle:                      # 먼저 고정 해제 → 이후 요청은 타깃으로
            del PINNED[s]
            LAST_SEEN.pop(s, None)
    for s, p in idle:
        dlog("session_timeout", session=s, decoy=p, idle=config.DECOY_TIMEOUT)
        pool.release(p, reason="timeout")

def _reaper():
    while True:
        time.sleep(max(0.2, min(1.0, config.DECOY_TIMEOUT / 4)))
        reap_idle()

def forward(port, method, path, body, headers, *, timeout=10):
    """요청 줄의 경로를 받은 글자 그대로 중계한다 (반례 C9).

    전에는 urllib 로 "http://host:port" + path 를 이어 붙였다. 그러면 urllib 가
    경로를 URL 로 다시 해석해서, 같은 요청을 타깃에 직접 보낸 것과 응답이 달라졌다.
      - 절대 URI(GET http://127.0.0.1:9101/__health): 포트 자리가 깨져 InvalidURL
      - 조각이 붙은 경로(/heartbeat#x): urllib 가 #x 를 떼고 /heartbeat 로 보냄
    http.client 는 putrequest 에 넘긴 경로를 요청 줄에 그대로 싣는다.
    4xx, 5xx 를 예외로 올리지 않으므로 상태 코드를 그대로 받는다."""
    conn = http.client.HTTPConnection(config.HOST, port, timeout=timeout)
    try:
        conn.request(method, path, body if method == "POST" else None, headers)
        r = conn.getresponse()
        return r.status, dict(r.getheaders()), r.read()
    finally:
        conn.close()

def target_mode():
    """타깃이 어느 모드인지 /__health 에서 읽어 한 번만 저장한다 (응답 형식: target:unpatched).
    run_demo.py 가 세 모드를 같은 로그 파일에 쌓으므로, 기록이 어느 모드 것인지 구분하려면 필요하다."""
    global TARGET_MODE
    if TARGET_MODE:
        return TARGET_MODE
    try:
        st, _, body = forward(config.TARGET_PORT, "GET", "/__health", None, {})
        if st == 200:
            TARGET_MODE = body.decode("utf-8", "replace").split(":")[-1]
    except Exception:
        pass                                    # 타깃이 아직 안 떴으면 다음 요청에서 다시 읽는다
    return TARGET_MODE or "unknown"

class Base(BaseHTTPRequestHandler):
    """공개 포트와 제어 포트가 함께 쓰는 부분."""

    def log_message(self, *a):
        pass

    def _reply(self, status, body, headers=None):
        self.send_response(status)
        for k, v in (headers or {}).items():
            if k.lower() in ("content-type",):
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _not_found(self):
        """타깃이 모르는 경로에 주는 것과 같은 404.

        Content-Type 까지 타깃의 404 와 같게 맞춘다(server/app.py 의 _send 기본값).
        본문만 같고 헤더가 다르면 헤더로 프록시의 응답임이 구분된다."""
        return self._reply(404, b"not found", {"Content-Type": "application/octet-stream"})

    def _fork(self, raw):
        msg = json.loads(raw)
        sid = msg["session"]
        port = pool.acquire()
        if port is None:
            dlog("fork_fail", session=sid, reason="decoy pool empty")
            return self._reply(503, b"no decoy")
        try:
            st, _, _ = forward(port, "POST", "/__hp/restore", raw,
                               {"Content-Type": "application/json"}, timeout=RESTORE_TIMEOUT)
        except (OSError, http.client.HTTPException) as exc:
            st = type(exc).__name__
        if st != 200:
            try:
                dlog("fork_fail", session=sid, reason=f"restore {st}")
            finally:
                threading.Thread(target=pool.release, args=(port,),
                                 kwargs={"reason": "restore_fail"}, daemon=True).start()
            return self._reply(503, b"restore failed")
        with LOCK:
            PINNED[sid] = port
            LAST_SEEN[sid] = time.time()
        dlog("fork_ok", session=sid, decoy=port)
        self._reply(200, b"forked")

class H(Base):
    """공개 포트. 공격자가 닿는 유일한 포트라고 전제한다(반례 C10)."""

    def _handle(self, method):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0))) if method == "POST" else None
        if CONTROL_PORT is None and self.path == "/__hp/fork":
            # config 에 CONTROL_PORT 가 없는 동안은 전과 같이 공개 포트에서 받는다.
            # 제어 포트가 생기기 전에 이 줄을 지우면 fork 가 아무 데도 닿지 않아
            # 허니패치가 전부 깨진다(hp.py 도 같은 조건으로 공개 포트에 보낸다).
            return self._fork(raw)
        if self.path.startswith("/__"):
            # 내부 제어 경로는 밖으로 열지 않는다. 타깃이나 미끼로 넘기면
            # /__health 로 미끼 정체가 드러나고(원논문 7절의 환경 차이 탐지),
            # /__hp/restore 로 공격자가 미끼 상태를 덮어쓸 수 있다.
            # 제어 포트가 생긴 뒤에는 /__hp/fork 도 여기서 막힌다(반례 C8).
            # 타깃이 모르는 경로에 주는 것과 똑같은 404 로 답해 구분되지 않게 한다.
            dlog("blocked", session=self.headers.get("X-Session-Id", "anonymous"),
                 method=method, path=self.path)
            return self._not_found()
        sid = self.headers.get("X-Session-Id", "anonymous")
        hdr = {"X-Session-Id": sid, "Content-Type": self.headers.get("Content-Type", "application/json")}
        port = PINNED.get(sid, config.TARGET_PORT)
        relayed = None
        try:
            relayed = forward(port, method, self.path, raw, hdr)
        except Exception as exc:
            err = exc                            # except 블록을 벗어나면 exc 가 풀린다
            if port != config.TARGET_PORT:
                # 미끼가 죽었다 (반례 C11). 미끼 장애는 공격자가 일으킨 일이 아닌데,
                # 고정된 세션만 404 를 받으면 그 세션이 특별히 다뤄진다는 것이 드러난다.
                # 같은 순간 새 세션은 타깃에서 200 을 받기 때문이다. 그래서 고정을 풀고
                # 타깃으로 다시 보낸다. DECOY_TIMEOUT 뒤 reap_idle 이 하는 일(고정 해제
                # 뒤 release)을 당겨서 하는 것이라 기존 동작과 어긋나지 않는다.
                dlog("decoy_dead", session=sid, decoy=port, error=type(err).__name__)
                if unpin(sid) is not None:
                    # release 는 미끼를 다시 띄우고 기동까지 기다리므로 몇 초가 걸린다.
                    # 요청 처리 중에 부르면 그 시간이 응답 시간에 그대로 실려
                    # 원논문 7절의 응답 시간 탐지 경로를 새로 만든다. 그래서 따로 돌린다.
                    threading.Thread(target=pool.release, args=(port,),
                                     kwargs={"reason": "decoy_dead"}, daemon=True).start()
                port = config.TARGET_PORT
                try:
                    relayed = forward(port, method, self.path, raw, hdr)
                except Exception as exc2:
                    err = exc2
            if relayed is None:
                # 중계가 깨져도 응답은 반드시 나가야 한다. 연결을 끊으면 같은 요청을
                # 타깃에 직접 보냈을 때와 반응이 달라져 프록시가 있다는 사실이 드러난다.
                # 타깃은 중계할 수 없는 요청 줄(비ASCII 경로 등)에 404 not found 를
                # 주므로 같은 응답을 돌려준다. 방어자 로그에는 사유를 남긴다.
                dlog("relay_fail", session=sid, method=method, path=self.path[:200],
                     error=type(err).__name__)
                return self._not_found()
        st, rh, body = relayed
        dlog("route", session=sid, to="decoy" if port != config.TARGET_PORT else "target", status=st)
        if rh.get("X-HP-Forked") == "1":                 # 타깃이 미끼로 넘김 → 재전송
            port = PINNED[sid]
            st, rh, body = forward(port, method, self.path, raw, hdr)
            dlog("route", session=sid, to="decoy", status=st, replay=True)
        # 기록은 공격자가 받는 응답에 영향을 주면 안 된다. 어떤 이유로 실패해도
        # 아래 _reply 는 그대로 나가야 하므로 통째로 감싼다.
        try:
            f = req_fields(raw)
            to_decoy = port != config.TARGET_PORT
            violation = f.get("over", 0) > 0 or f.get("declared_len", 0) < 0
            # 미끼로 갔거나, 위반 입력이거나, 서버가 못 읽는 형식일 때만 남긴다.
            # 정상 사용자 요청과 내부 경로(/__)는 제외한다.
            if not self.path.startswith("/__") and (to_decoy or violation or f.get("malformed")):
                alog("request", session=sid, mode=target_mode(), method=method, path=self.path,
                     to="decoy" if to_decoy else "target",
                     status=st, resp_len=len(body), leaks=count_leaks(body), **f)
        except Exception:
            pass
        touch(sid)                                        # 미끼 고정 세션이면 마지막 요청 시각 갱신
        self._reply(st, body, rh)                         # 내부 헤더(X-HP-*)는 제거됨

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

class Control(Base):
    """내부 제어 포트. 타깃의 hp_fork() 가 보내는 /__hp/fork 만 받는다 (반례 C8).

    원논문 3절은 CR-Controller 와 CR-Service 가 유닉스 도메인 소켓으로 이야기한다.
    제어 경로를 공개 경로에 두지 않는다는 점만 축소 구현에서 따라 쓴 것이다.
    127.0.0.1 에만 바인딩하지만, 이 구현은 타깃(9000)과 미끼(9101, 9102)도 모두
    127.0.0.1 에 열려 있다. 그래서 이 분리는 "공격자는 공개 포트에만 닿는다"는
    위협 모델 전제(반례 C10, Issue #24) 위에서만 뜻이 있다."""

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/__hp/fork":
            return self._fork(raw)
        dlog("control_reject", method="POST", path=self.path[:200])
        return self._not_found()

    def do_GET(self):
        dlog("control_reject", method="GET", path=self.path[:200])
        return self._not_found()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=config.PROXY_PORT)
    ap.add_argument("--control-port", type=int, default=CONTROL_PORT,
                    help="내부 제어 포트(/__hp/fork). 없으면 제어 포트를 열지 않고 공개 포트에서 받는다")
    a = ap.parse_args()
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    os.makedirs(os.path.dirname(ATTACK_LOG_PATH), exist_ok=True)
    pool.init(log=dlog)
    pool.start_all()                                   # 미끼 프로세스는 pool이 띄우고 관리
    threading.Thread(target=_reaper, daemon=True).start()   # 미끼 세션 타임아웃 감시
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))   # terminate() 시 미끼도 함께 정리
    ctl = None
    if a.control_port is not None:
        # 공개 포트보다 먼저 띄운다. 타깃은 공격을 받자마자 fork 를 보내므로,
        # 제어 포트가 아직 안 열려 있으면 그 fork 가 실패한다.
        ctl = ThreadingHTTPServer((config.HOST, a.control_port), Control)
        threading.Thread(target=ctl.serve_forever, daemon=True).start()
        dlog("control_up", port=a.control_port)
    try:
        ThreadingHTTPServer((config.HOST, a.port), H).serve_forever()
    finally:
        if ctl is not None:
            ctl.server_close()                              # 제어 포트를 놓아준다
        pool.stop_all()

if __name__ == "__main__":
    main()
