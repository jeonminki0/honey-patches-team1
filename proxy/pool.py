"""미끼 풀 관리 (원논문 3절 LXC Controller 대응).
- start_all(): 미끼 서버 프로세스를 config.DECOY_PORTS 마다 하나씩 띄움
- acquire():   사용 가능한 미끼 포트를 하나 꺼냄 (없으면 None). 풀에서 놀던 미끼가 죽어 있으면 건너뛰고
               백그라운드에서 다시 띄운다 (C11, Issue #28). 확인은 poll()만 해서 공격 응답 시간이 늘지 않는다
- release(p):  해당 미끼 프로세스 종료(destroy) → 같은 포트로 새로 띄움(clone·start) → 풀에 되돌림
- stop_all():  모든 미끼 프로세스 종료
미끼는 proxy/decoy_launcher.py로 감싸 띄운다 (C7, Issue #16). pool은 launcher의 stdin 파이프를 쥐고 있고,
파이프가 닫히면(정상 종료, release, 또는 프록시가 강제 종료되어 운영체제가 닫음) launcher가 미끼를 정리하고 끝난다.
종료는 항상 "파이프 닫기"로 하고, STOP_TIMEOUT 안에 안 끝날 때만 강제 종료한다.
release()는 기존 launcher·미끼가 끝났고 포트가 비었음을 확인한 뒤에만 같은 포트에 새 미끼를 띄운다 (PR #42 리뷰).
원논문과 차이: LXC 컨테이너 + overlayfs 재생성 대신 로컬 프로세스 재시작(빈 상태로 다시 시작)."""
import os, signal, socket, subprocess, sys, threading, time, urllib.request
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from honeypatch import config

LOCK = threading.Lock()
AVAILABLE = list(config.DECOY_PORTS)   # 미끼 풀 (사용 가능)
PROCS = {}                             # port -> subprocess.Popen
_log = lambda event, **kw: None        # proxy.py가 dlog를 넘겨 줌 (방어자 내부 로그)
LAUNCHER = os.path.join(ROOT, "proxy", "decoy_launcher.py")
WINDOWS = os.name == "nt"
STOP_TIMEOUT = 5.0                     # 파이프를 닫은 뒤 launcher가 끝나기를 기다리는 시간(초)
GONE_TIMEOUT = 2.0                     # release(): 기존 launcher·미끼 종료와 포트 비움을 확인하는 시간(초)
FORCE_WAIT = 2.0                       # 강제 종료 뒤 종료를 기다리는 최대 시간(초). 넘으면 "종료 확인 실패"로 본다
_stopping = False                      # stop_all() 뒤에는 release()가 미끼를 새로 띄우지 않는다
_DYING = set()                         # release()가 PROCS에서 꺼내 정리 중인 launcher (stop_all()도 기다린다)

def init(log=None):
    global _log
    if log is not None:
        _log = log

def _note(event, **kw):
    """방어자 로그. 로그 쓰기의 I/O 오류가 미끼 정리·재기동 흐름을 끊지 않게 한다 (PR #42 리뷰)."""
    try:
        _log(event, **kw)
    except Exception:
        pass

def _spawn(port):
    """launcher를 띄우고 stdin 파이프를 쥔다. POSIX는 새 세션으로 띄워 마지막 수단(killpg)이 미끼까지 닿게 한다."""
    extra = {} if WINDOWS else {"start_new_session": True}
    return subprocess.Popen(
        [sys.executable, LAUNCHER, "--mode", "honeypatched", "--role", "decoy", "--port", str(port)],
        cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra)

def _wait_up(port, tries=50):
    for _ in range(tries):
        try:
            urllib.request.urlopen(f"http://{config.HOST}:{port}/__health", timeout=0.5)
            return True
        except Exception:
            time.sleep(0.1)
    return False

def _close(proc):
    """파이프를 닫아 launcher에 종료를 알린다 (launcher가 미끼를 정리하고 끝남)."""
    try:
        proc.stdin.close()
    except (OSError, AttributeError):
        pass

def _group_alive(proc):
    """POSIX: launcher의 프로세스 그룹(start_new_session으로 만든 세션)에 남은 프로세스가 있는가.
    launcher가 먼저 끝나도 미끼(server/app.py)는 이 그룹에 남는다. Windows는 확인 수단이 없어 False (한계)."""
    if WINDOWS:
        return False
    try:
        os.killpg(proc.pid, 0)               # 신호 0: 존재 확인만
        return True
    except ProcessLookupError:
        return False
    except OSError:                          # 권한 오류 등 → 남아 있다고 본다
        return True

def _finish(proc):
    """launcher가 끝나기를 기다린다. STOP_TIMEOUT 안에 안 끝날 때만 강제 종료.
    launcher가 끝났어도 같은 그룹에 미끼가 남아 있으면 강제 종료한다 (POSIX, PR #47 리뷰).
    모든 기다림에 시간 제한이 있다. launcher와 그룹의 종료를 확인하면 True, FORCE_WAIT 안에 못 하면 False."""
    try:
        proc.wait(timeout=STOP_TIMEOUT)
        if _group_alive(proc):               # launcher가 먼저 끝나 미끼만 남은 경우
            _note("decoy_group_left", pid=proc.pid)
            _force(proc)
    except subprocess.TimeoutExpired:
        _note("decoy_force_kill", pid=proc.pid)
        _force(proc)
    deadline = time.time() + FORCE_WAIT
    while True:
        done = proc.poll() is not None and not _group_alive(proc)
        if done or time.time() >= deadline:
            break
        time.sleep(0.05)
    if not done:
        _note("decoy_stop_unconfirmed", pid=proc.pid)
    return done

def _force(proc):
    """마지막 수단: launcher와 미끼를 함께 강제 종료한다. 기다림은 시간 제한이 있다.
    POSIX는 launcher가 이미 끝났어도 같은 그룹에 남은 미끼까지 killpg로 끈다."""
    if WINDOWS:                             # terminate()는 launcher만 죽이므로 자식까지 트리째 종료
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        return
    if proc.poll() is None:
        proc.terminate()                    # launcher의 SIGTERM 처리가 미끼를 정리
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
    if proc.poll() is None or _group_alive(proc):
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # launcher와 미끼(같은 세션)를 함께
        except OSError:
            pass

def _port_free(port):
    """포트에 아무도 bind하고 있지 않은지 (미끼 server/app.py와 같은 방식으로 bind해 본다)."""
    with socket.socket() as s:
        if not WINDOWS:                      # app.py(HTTPServer)도 SO_REUSEADDR → TIME_WAIT은 비었다고 본다
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((config.HOST, port))
            return True
        except OSError:
            return False

def _gone(proc, port):
    """기존 launcher가 끝났고(poll), 같은 세션의 미끼도 끝났고(POSIX), 포트가 비었는지. 기다리지 않는다."""
    if proc is not None and (proc.poll() is None or _group_alive(proc)):
        return False
    return _port_free(port)

def _wait_gone(proc, port, timeout=GONE_TIMEOUT):
    deadline = time.time() + timeout
    while True:
        if _gone(proc, port):
            return True
        if time.time() >= deadline:
            return False
        time.sleep(0.05)

def _kill(proc):
    """파이프를 닫고 종료를 기다린다. 종료를 확인하면 True (proc이 없으면 True)."""
    if proc is None:
        return True
    _close(proc)
    return _finish(proc)

def start_all():
    """미끼 프로세스를 모두 띄운다 (기동 완료를 기다리지는 않음)."""
    global _stopping
    with LOCK:
        _stopping = False
        for p in config.DECOY_PORTS:
            if p not in PROCS:
                PROCS[p] = _spawn(p)

def stop_all():
    global _stopping
    with LOCK:
        _stopping = True                     # 이후 release()는 새 미끼를 띄우지 않는다
        procs = list(PROCS.values()) + list(_DYING)   # release()가 정리 중인 launcher도 함께 기다린다
        PROCS.clear()
    for proc in procs:                       # 파이프를 먼저 모두 닫고(동시에 정리 시작) 하나씩 기다림
        _close(proc)
    for proc in procs:                       # 그룹에 남은 미끼까지 확인한다. 확인 못 한 launcher는 _DYING에 남긴다
        if _finish(proc):
            with LOCK:
                _DYING.discard(proc)

def acquire():
    """사용 가능한 미끼 포트 하나를 꺼낸다. 풀이 비었으면 None.

    풀에서 놀던 미끼가 죽었는지 launcher의 poll()로만 확인한다 (C11, Issue #28). 미끼(server/app.py)가 죽으면
    launcher도 곧바로 끝나므로(decoy_launcher.py의 watch_child), 끝난 launcher의 포트는 건너뛰고 백그라운드에서
    release()로 다시 띄운다. poll()은 기다리지 않는 상태 조회라 공격 응답 경로에 시간이 거의 더해지지 않는다.
    여기서 미끼를 직접 띄우면 기동 대기(약 0.6초)가 공격 응답 시간에 실려 원논문 7절의 시간 기반 탐지 경로가
    생기므로 하지 않는다(PR #35에서 release를 별도 스레드로 뺀 것과 같은 이유)."""
    dead = []
    port = None
    with LOCK:
        while AVAILABLE:
            p = AVAILABLE.pop(0)
            proc = PROCS.get(p)
            if proc is not None and proc.poll() is not None:
                dead.append((p, proc.pid, proc.returncode))   # 풀에서 빼 둔다 → release()가 받아 준다
                continue
            port = p
            break
    for p, pid, rc in dead:
        _note("decoy_dead_idle", decoy=p, pid=pid, returncode=rc)
        threading.Thread(target=release, args=(p,), kwargs={"reason": "dead_idle"}, daemon=True).start()
    return port

def release(port, reason="manual"):
    """destroy → clone → start 후 풀에 되돌린다. 재기동에 성공하면 True.
    요청 처리 경로에서 기다리지 않도록 proxy.py·acquire()는 이 함수를 백그라운드 스레드로 부른다.

    stop_all()과 겹쳐도 종료 뒤에 미끼가 남거나 새로 뜨지 않게 한다 (PR #42 리뷰).
    - destroy 중인 기존 launcher는 _DYING에 두어 stop_all()이 함께 닫고 기다린다.
    - "_stopping인가" 확인과 _spawn(), PROCS 등록을 같은 LOCK 안에서 한다. 그러면 stop_all()이
      먼저 시작했으면 새 미끼를 띄우지 않고, 나중에 시작하면 PROCS에 등록된 새 미끼를 stop_all()이 정리한다.
    destroy가 예외로 끝나도 기존 미끼의 종료를 확인하기 전에는 같은 포트에 새 미끼를 띄우지 않는다 (PR #42 리뷰 2차).
    - 기존 launcher가 끝나고(poll) 같은 세션의 미끼도 끝나고 포트가 비었는지 확인한 뒤에만 _spawn()
    - 확인되지 않으면 강제 종료(_force)를 한 번 더 하고 다시 확인
    - 그래도 안 되면 새 미끼를 띄우지 않는다. 포트는 풀에서 빠진 채로 두고, 기존 launcher는 _DYING에 남겨
      stop_all()이 정리하게 한다 (release ok=false, skipped="old_not_stopped").
    destroy의 기다림은 모두 시간 제한이 있어(STOP_TIMEOUT, FORCE_WAIT), 종료가 무시되어도 위 확인·포기 단계로
    넘어간다. POSIX는 launcher가 먼저 끝나도 같은 그룹에 남은 미끼를 확인·정리한다 (PR #47 리뷰)."""
    with LOCK:
        if _stopping or port in AVAILABLE or port not in config.DECOY_PORTS:
            return False                     # 종료 중이거나, 이미 풀에 있거나, 미끼 포트가 아님
        old = PROCS.pop(port, None)
        if old is not None:
            _DYING.add(old)
    error = None
    try:
        _kill(old)                           # destroy: 공격자 상태가 남은 프로세스 제거 (시간 제한 있음)
    except Exception as e:                   # 정리 중 예외나 종료 확인 실패 → 아래에서 종료를 직접 확인한다
        error = e
    gone = _wait_gone(old, port)
    if not gone and old is not None:         # 마지막 수단을 한 번 더 하고 다시 확인
        _note("decoy_force_kill", pid=old.pid, decoy=port, retry=True)
        try:
            _force(old)
        except Exception as e:
            error = error or e
        gone = _wait_gone(old, port)
    with LOCK:
        if gone:
            _DYING.discard(old)              # 종료를 확인한 것만 정리 대상에서 뺀다
        stopping = _stopping
        new = None if (stopping or not gone) else _spawn(port)   # clone·start: 확인과 시작 사이에 틈이 없다
        if new is not None:
            PROCS[port] = new                # 등록해 두면 이후의 stop_all()이 정리한다
    if new is None:                          # 종료 중이면 "stopping", 기존 미끼 종료를 확인 못 했으면 "old_not_stopped"
        skipped = "stopping" if stopping else "old_not_stopped"
        _note("release", decoy=port, reason=reason, ok=False,
              old_pid=old.pid if old else None, new_pid=None, skipped=skipped,
              **({"error": repr(error)} if error else {}))
        return False
    ok = _wait_up(port)
    with LOCK:
        mine = (not _stopping) and PROCS.get(port) is new   # 기동 대기 중 stop_all()이 정리했으면 False
        if mine and ok:
            AVAILABLE.append(port)
    ok = ok and mine
    _note("release", decoy=port, reason=reason, ok=ok,
          old_pid=old.pid if old else None, new_pid=new.pid, **({"error": repr(error)} if error else {}))
    return ok
