# m. C11 남은 부분: 풀에서 놀고 있던 미끼가 죽으면 풀이 감지하지 못함 (Issue #28), 수정 후

- 기준 커밋: `c75ee4c` (브랜치 `fix/c11-pool-health`, `proxy/pool.py`만 수정) · 실행 환경: Ubuntu (WSL2), Python 3.12.3
- 확인 스크립트: [`tests/decoy_pool/check_idle_death.py`](../../tests/decoy_pool/check_idle_death.py) · 수정 전: [`evidence/before/m_c11_idle_decoy_death.md`](../before/m_c11_idle_decoy_death.md)

## 입력
수정 전과 같다. 허니패치 모드, 미끼 풀 2개(9101, 9102), 제어 포트 8081, 공개 포트(8080) 경유 `POST /heartbeat`.

| 단계 | 내용 |
|---|---|
| 1 | 기준 공격 `idle-base` `{"payload":"hi","length":64}`, 그 미끼는 release로 되돌림 → 풀 `[9102, 9101]` |
| 2 | 다음에 배정될 미끼 9102를 죽인다. 풀에는 알리지 않는다 |
| 3 | 곧바로 공격 `idle-attacker-1` hi/64 |
| 4 | 5초 안에 9102가 다시 떴는지, 풀 목록 |
| 5 | 공격 1의 미끼를 되돌린 뒤 새 공격자 2명(`idle-cap-1`, `idle-cap-2`) hi/64 |
| 6 | 정상 사용자 `user-normal` `{"payload":"hello","length":5}` |

미끼를 죽이는 방법도 수정 전과 같은 두 가지(A. Linux `server/app.py` PID SIGKILL, B. launcher 파이프 닫기)로 돌렸고 결과가 같았다.

## 실행 명령
```bash
python3 tests/decoy_pool/check_idle_death.py     # 방법 B
# 방법 A는 수정 전과 같은 임시 래퍼(kill_idle_decoy()만 Linux PID SIGKILL로 바꿈, 커밋하지 않음)
```

## 출력 (방법 A)

| 단계 | 수정 전 | 수정 후 |
|---|---|---|
| 2 미끼 9102 종료 | launcher 종료 코드 0, 풀 목록 `[9102, 9101]` 그대로 | 같음 (종료 자체는 같다) |
| 3 공격 1 | **400 `bad heartbeat`**, fork 로그 없음 | **200, 64B, 진짜 비밀 0, `fork_ok decoy=9101`**. 같은 순간 `decoy_dead_idle decoy=9102` 기록 |
| 4 5초 안 | 9102 돌아오지 않음, 풀 `[9101]` | 9102가 **새 pid로 다시 뜸**(4192 → 4218), `/__health` 200, 풀 `[9102]` (9101은 공격 1이 사용 중) |
| 5 풀 크기 확인 | 1명만 미끼, 2번째 `fork_fail decoy pool empty`·400 | **2명 모두 미끼** (`fork_ok` 9102, 9101) |
| 6 정상 사용자 | 200 `hello` | 200 `hello` |

`check_idle_death.py` 판정: 수정 전 **2/5** → 수정 후 **5/5** (종료 코드 0).

| 확인 항목 | 수정 전 | 수정 후 |
|---|---|---|
| 미끼가 죽은 직후의 공격도 살아 있는 미끼로 (200, fork_ok, 비밀 0) | FAIL (400) | PASS (200, 9101) |
| 응답 시간이 기준 + 300ms 안 | PASS | PASS |
| 죽은 포트가 5초 안에 새 프로세스로 풀에 돌아옴 | FAIL | PASS |
| 새 공격자 2명(풀 크기)이 모두 미끼를 받음 | FAIL | PASS |
| 정상 사용자는 영향 없음 | PASS | PASS |

### 응답 시간 (방법 B, 각 7회, 같은 스크립트)

| | 기준 공격 (기동 직후 첫 공격, fork 포함) | 미끼가 죽은 직후의 공격 |
|---|---|---|
| 수정 전 (`502b9e5`) | 중앙값 25ms, 범위 22~35ms | 중앙값 **11ms**, 범위 9~17ms (7회 모두 400, fork 없음) |
| 수정 후 (`c75ee4c`) | 중앙값 25ms, 범위 20~32ms | 중앙값 **7ms**, 범위 5~11ms (7회 모두 200, fork 포함) |

- 죽은 직후의 공격이 수정 후에도 늘지 않았다. 수정 후에는 fork까지 하는데도 수정 전(실패 경로)보다 짧다.
- 기준 공격은 기동 직후 첫 연결이라 더 길다. 같은 실행에서 이후의 정상적인 미끼 공격(5단계)은 6~8ms로, 죽은 직후 공격(7ms)과 같은 수준이다.
- 재기동(약 0.6초)은 요청 처리 밖의 스레드에서 일어나므로 응답 시간에 실리지 않는다(원논문 §7 응답 시간 탐지).

### stop_all() 중 재기동 (`_stopping`)

`release()`가 새 미끼의 기동을 기다리는 사이 `stop_all()`을 부르는 시험이다. 임시 시험 스크립트로, 기동 대기만 0.5초 늘려 확실히 겹치게 했다(커밋하지 않음).

| | release 로그 | stop_all 뒤 `PROCS` | 미끼 포트 점유 |
|---|---|---|---|
| 수정 전 | `ok: true` (새 미끼 등록) | `{9101: …}` 남음 | **9101 점유** (프로세스가 끝날 때 C7 파이프 EOF로 정리됨) |
| 수정 후 | `ok: false` (새 미끼 바로 정리) | `{}` | 없음 |

**리뷰 반영 (PR #42, 김영석 리뷰):** 위 처리에도 틈이 남아 있었다. `release()`가 기존 미끼를 정리(destroy)하는 동안 `stop_all()`이 끝나면, 그 **뒤에** `_spawn()`이 새 미끼를 띄웠다. 또 정리 중인 기존 미끼는 `PROCS`에서 빠져 있어 `stop_all()`이 반환될 때 아직 살아 있었다.

- 시각을 찍어 확인한 순서(수정 전): `release`가 기존 미끼 정리 시작(0.13초), `stop_all` 호출과 반환(0.23초), 기존 미끼 정리 끝(1.63초), **`_spawn(9101)`(1.63초, stop_all 반환 뒤)**, 새 미끼 정리(1.74초).
- 고친 내용:
  - "`_stopping`인가" 확인, `_spawn()`, `PROCS` 등록을 같은 LOCK 안에서 한다. `stop_all()`이 먼저 시작했으면 새 미끼를 띄우지 않고, 나중에 시작하면 등록된 새 미끼를 `stop_all()`이 정리한다.
  - 정리 중인 기존 launcher는 `_DYING`에 두어 `stop_all()`이 함께 닫고 기다린다.
- destroy → clone → start 순서와 C7(파이프 EOF) 정리는 그대로다.

임시 시험(커밋하지 않음, 각 2~3회):

| 시험 | 수정 전 (`ffb1c83`) | 수정 후 |
|---|---|---|
| destroy 중 `stop_all()` (기존 미끼 정리를 1.5초 늦춤) | FAIL: `stop_all()` 반환 시 기존 미끼 살아 있음, 반환 뒤 `_spawn` 1회, 9101 점유 | PASS: 반환 시 기존 미끼 정리됨, 반환 뒤 `_spawn` 0회, 점유 없음 (`release` 로그 `skipped: stopping`) |
| 기동 대기 중 `stop_all()` (기동 대기를 0.8초 늦춤) | FAIL: `stop_all()` 반환 직후 9101 점유 | PASS: 반환 직후 점유 없음, `PROCS` 빈 상태 |

**리뷰 반영 2차 (PR #42, 김영석 리뷰 2026-12-01 14:43):** 위 수정에도 `release()`의 기존 미끼 정리(`_kill(old)`)가 **예외로 끝나면** `finally`에서 곧바로 `_spawn(port)`이 실행됐다. 기존 launcher·미끼가 끝났는지 확인하지 않은 채 같은 포트에 새 미끼를 띄운 것이다. 이때 기존 launcher는 `_DYING`에서도 빠져, `stop_all()`도 정리하지 못했다. 실제 코드에서는 강제 종료 직전 로그(`decoy_force_kill`)의 I/O 예외로 이 경로에 들어간다.

- 고친 내용 (`proxy/pool.py`, main `4358c5a` 기준 브랜치 `fix/c11-release-kill-failure`):
  - (a) `_kill(old)`의 예외를 잡고, 기존 launcher가 끝났는지(`poll()`), 같은 세션의 미끼(`server/app.py`)가 끝났는지(POSIX `killpg(pid, 0)`), 포트가 비었는지(bind 시도)를 `GONE_TIMEOUT`(2초) 안에서 확인한다. 셋 다 확인된 뒤에만 `_spawn()`한다.
  - (b) 확인되지 않으면 기존 마지막 수단(Windows `taskkill /T /F`, POSIX `terminate` 후 `killpg SIGKILL`)을 한 번 더 하고 다시 확인한다. 이번에는 launcher가 이미 끝났어도 세션에 남은 미끼까지 `killpg`한다.
  - (c) 그래도 확인되지 않으면 새 미끼를 띄우지 않는다. 포트는 풀(`AVAILABLE`·`PROCS`)에서 빠진 채로 두고, 기존 launcher는 `_DYING`에 남겨 `stop_all()`이 정리하게 한다. 방어자 로그: `release ok=false, skipped="old_not_stopped", error=...`.
  - 방어자 로그 쓰기를 `_note()`로 감싸, 로그 I/O 오류가 정리·재기동 흐름을 끊지 않게 했다. 예외가 있었던 `release`에만 `error` 필드가 붙는다.
- 그대로인 것:
  - `release()`는 지금처럼 백그라운드(proxy의 스레드, `reap_idle`, `acquire()`의 스레드)에서만 돈다. 확인 대기는 그 스레드에만 붙고, `acquire()`와 공격 응답 경로에는 붙지 않는다.
  - 정상 정리 경로에서는 확인이 바로 통과해 추가 대기가 없다.
  - C7 파이프 EOF 정리, `_stopping`·`_DYING` 처리, destroy → clone → start 순서도 그대로다. 종료 확인과 `_spawn()`, `PROCS` 등록은 여전히 같은 LOCK 안에서 한다.

임시 재현 시험(커밋하지 않음, Ubuntu WSL2, Python 3.12.3): 공격자에게 배정된 9101을 `release()`한다. `_spawn()`을 감싸, 호출 순간의 기존 launcher `poll()`과 9101 점유를 기록한다.

| 변형 | 수정 전 (`4358c5a`) | 수정 후 |
|---|---|---|
| A. 강제 종료 직전 로그가 OSError (`STOP_TIMEOUT=0`) | FAIL: `release`가 예외로 끝남. 기존 launcher 살아 있고 9101 점유 중에 `_spawn(9101)` | PASS: 기존 launcher 종료(rc 0)·포트 빈 뒤 `_spawn`, 새 미끼 1개만 풀에 복귀 |
| B. 기존 launcher의 파이프 닫기가 OSError | FAIL: 위와 같음. `stop_all()` 뒤에도 기존 launcher·미끼가 고아로 남음 | PASS: 2초 확인 실패 → 강제 종료 재시도 → 종료 확인 뒤 `_spawn`, `stop_all()` 뒤 잔류 없음 (`release ok=true, error="OSError(...)"`) |
| C. B + 강제 종료도 효과 없음 | FAIL: 기존이 살아 있는 채로 `_spawn`, `_DYING`에 없음, `stop_all()` 뒤 고아 | PASS: `_spawn` 0회, 9101은 풀에서 빠짐, 기존은 `_DYING`에 남음, `release ok=false skipped=old_not_stopped`, 이후 `stop_all()`이 정리 |

합계: 수정 전 1/9, 수정 후 9/9. 수정 전 B·C의 고아는 시험이 직접 `killpg`로 치웠다.

(c)로 빠진 포트는 지금은 프록시를 다시 띄울 때까지 돌아오지 않는다. 다시 시도하는 방법은 PR 설명에 제안으로 적었다.

회귀 (2차 수정 후, 같은 환경): `run_demo` 15/15, `run_extra` 16/17 (남은 FAIL `C5-session-spoofing`), `check_idle_death` 5/5, `check_orphan` PASS, `check_release` 6/6, `check_timeout` 6/6, `check_files` 5/5, `decoy_death_parity` 3건 중 0건 어김. 실행 후 8080·8081·9000·9101·9102 점유 없음.

**리뷰 반영 3차 (PR #47, 김영석 리뷰):** 2차 수정에 남은 두 가지를 고쳤다.

1. **강제 종료가 실패하면 `release()`가 멈췄다.** `_finish()` 마지막 줄의 `proc.wait()`에 시간 제한이 없었다. 그래서 파이프 닫기·`terminate`·`killpg`가 모두 효과 없는 launcher에서는 `release()`가 거기서 멈춰, 2차에서 넣은 재확인(b)·포기(c) 단계로 가지 못했다.
2. **POSIX에서 launcher가 먼저 끝나면 `stop_all()`이 미끼를 남겼다.** `stop_all()`은 launcher의 `wait()`가 돌아오면 끝났다고 봤다. launcher만 먼저 죽고 미끼(`server/app.py`)가 같은 프로세스 그룹에 살아 있으면, 미끼와 포트가 그대로 남았다.

- 고친 내용 (`proxy/pool.py`):
  - `_finish()`의 기다림을 모두 시간 제한으로 바꿨다(`STOP_TIMEOUT` 5초, 강제 종료 뒤 `FORCE_WAIT` 2초). 시간 안에 launcher와 그 그룹의 종료를 확인하면 True를, 못 하면 False(방어자 로그 `decoy_stop_unconfirmed`)를 돌려준다. `release()`는 False도 "종료 확인 실패"로 보고 2차의 (b) 강제 종료 재시도 → (c) 포기(포트 제외, `_DYING` 유지, `release ok=false skipped=old_not_stopped`)로 이어간다.
  - `_group_alive()`를 추가했다. launcher의 프로세스 그룹(`start_new_session`으로 만든 세션, pgid = launcher pid)에 남은 프로세스가 있는지 `killpg(pgid, 0)`로 본다. `_finish()`는 launcher가 끝났어도 그룹이 남아 있으면 `_force()`(그룹 `killpg SIGKILL`)를 하고 다시 확인한다(로그 `decoy_group_left`). `_gone()`과 `_force()`도 같은 함수를 쓴다.
  - `stop_all()`은 그룹까지 종료가 확인된 launcher만 `_DYING`에서 뺀다.
- 그대로인 것: 정상 경로에서는 launcher가 미끼를 정리하고 끝나므로 그룹이 이미 비어 있고, 추가 대기가 없다. `release()`는 백그라운드에서만 돈다. C7, `_stopping`·`_DYING`, destroy → clone → start 순서, Windows `taskkill /PID … /T /F`도 그대로다.
- **Windows 한계 (그대로 둠):** Windows에는 POSIX 프로세스 그룹 확인(`killpg(pgid, 0)`)에 해당하는 수단을 쓰지 않았다(`_group_alive()`는 항상 False). launcher가 먼저 끝나면 미끼는 부모 없는 프로세스가 되어 `taskkill /T`의 트리에서도 빠진다. 그래서 `stop_all()`은 이 미끼를 정리하지 못한다. `release()`에서는 포트 점유 확인에 걸려 새 미끼를 띄우지 않고 (c)로 포트를 뺀다. 이 경우는 Windows에서 돌려 보지 않았다.
- **POSIX 참고:** `killpg`는 launcher pid를 pgid로 쓴다. 그룹이 완전히 비고 그 번호가 다른 세션 리더에 다시 쓰이면 다른 프로세스를 가리킬 수 있다. 확인과 종료가 몇 초 안에 끝나 실제로는 드물고, 기존 마지막 수단(`killpg SIGKILL`)에도 있던 성질이다.

임시 재현 시험(커밋하지 않음, Ubuntu WSL2, Python 3.12.3):

| 시험 | 수정 전 (`1b602fd`) | 수정 후 |
|---|---|---|
| D. 종료를 무시하는 기존 launcher (파이프 닫기·`terminate`·`killpg` 무효) 에 `release(9101)` | FAIL: 30초가 지나도 `release()`가 안 돌아옴(`_finish()`의 `proc.wait()`에서 멈춤). 시험이 그룹을 SIGKILL해서 풀어 줌 | PASS: 15.1초에 False 반환. `_spawn` 0회, 9101은 풀에서 빠짐, 기존은 `_DYING`에 남음, `release ok=false skipped=old_not_stopped`. 이어서 `stop_all()`이 정리 |
| E. launcher만 SIGKILL, 미끼는 살려 둔 채 `stop_all()` | FAIL: `stop_all()`이 0.01초 만에 끝남. 그룹 남음, 9101 점유 | PASS: `stop_all()` 0.05초, 그룹 비고 9101 점유 없음 |
| 2차의 A·B·C | — | 9/9 PASS (A 0.16초, B 2.13초, C 6.03초) |

합계: D·E 수정 전 0/3 → 수정 후 4/4. D의 15초는 확인 단계별 상한의 합이다(5 + 2 + 2 + 2 + 2 + 2초). 백그라운드 `release()` 스레드에만 걸리는 시간이다.

회귀 (3차 수정 후, 같은 환경): `run_demo` 15/15, `run_extra` 16/17 (남은 FAIL `C5-session-spoofing`), `check_idle_death` 5/5, `check_orphan` PASS, `check_release` 6/6, `check_files` 5/5, `decoy_death_parity` 3건 중 0건 어김. `check_timeout`은 첫 실행에서 5/6이었다. 시험 프로세스의 `time.sleep(18)`이 64초 걸려(18.0s → 82.2s) 세션 타임아웃 30초를 넘겼다. 요청 처리 경로가 아닌 시험 쪽 대기 구간이고, 다시 돌린 두 번은 모두 6/6이었다(18.0s → 36.0s). 실행 후 8080·8081·9000·9101·9102 점유 없음, 미끼·프록시 프로세스 0.

## 관찰
1. **`acquire()`가 launcher의 `poll()`로 죽은 미끼를 건너뛴다.**
   - 미끼(`server/app.py`)가 죽으면 launcher가 곧바로 끝난다(`decoy_launcher.py`의 `watch_child`). 그래서 끝난 launcher가 곧 죽은 미끼다.
   - `poll()`은 기다리지 않는 프로세스 상태 조회다. Windows·macOS·Linux에서 같은 코드로 동작하고, 운영체제 명령을 쓰지 않는다.
2. **죽은 포트는 버리지 않고 백그라운드에서 다시 띄운다.**
   - 풀에서 뺀 뒤 기존 `release(port, reason="dead_idle")`을 별도 스레드로 돌린다. 그래서 destroy → clone → start 순서와 `release` 로그 형식이 그대로다.
   - 방어자 로그에 `decoy_dead_idle`(죽은 launcher pid와 종료 코드), 이어서 `release reason=dead_idle`이 남는다.
3. **공격자 쪽에서는 차이가 보이지 않는다.** 미끼가 죽은 직후의 공격도 다른 공격과 같은 200·64B(가짜 값)를 받고, 응답 시간도 같은 수준이다.
4. **C7은 그대로다.** `check_orphan` PASS(프록시 강제 종료 후 미끼 잔류 0). `stop_all()` 뒤 진행 중이던 재기동이 새 미끼를 남기던 틈도 `_stopping`으로 막았다.
5. **남은 한계 (이 수정 범위 밖):**
   - (a) 풀에서 놀던 미끼가 **모두 동시에** 죽으면, 재기동이 끝날 때까지(약 0.6초) 온 공격은 `decoy pool empty`로 fork에 실패한다. 이때 원래 패치 동작인 400을 받는다.
   - (b) `poll()` 확인과 프록시의 restore 중계 사이(수 ms)에 미끼가 죽는 경우, 그리고 **살아 있지만 응답하지 않는** 미끼는 이 확인으로 못 잡는다. 프록시 `_fork()`의 restore 중계 실패를 처리하는 안전장치가 필요하다(`proxy/proxy.py`, 별도 Issue).

## 회귀 (수정 후, 같은 환경)
- `python3 demo/run_demo.py`: **15/15 통과**
- `python3 demo/run_extra.py`: **16/17 통과** (남은 FAIL: `C5-session-spoofing`, 의도된 결과)
- `tests/decoy_pool/`: `check_release` 6/6, `check_files` 5/5, `check_timeout` 6/6, `check_orphan` PASS, `check_idle_death` 5/5
- `evidence/after/decoy_death_parity.py`(C11 프록시 쪽, 고정된 미끼 사망): 3건 중 0건 어김
- 실행 후 남은 프로세스 0, 8080·8081·9000·9101·9102 점유 없음

## 로그 발췌 (방법 A, 시각 `t` 제외)

defender.jsonl:
```json
{"event": "fork_ok", "session": "idle-base", "decoy": 9101}
{"event": "route", "session": "idle-base", "to": "target", "status": 200}
{"event": "route", "session": "idle-base", "to": "decoy", "status": 200, "replay": true}
{"event": "release", "decoy": 9101, "reason": "check", "ok": true, "old_pid": 4191, "new_pid": 4210}
{"event": "decoy_dead_idle", "decoy": 9102, "pid": 4192, "returncode": 0}
{"event": "fork_ok", "session": "idle-attacker-1", "decoy": 9101}
{"event": "route", "session": "idle-attacker-1", "to": "target", "status": 200}
{"event": "route", "session": "idle-attacker-1", "to": "decoy", "status": 200, "replay": true}
{"event": "release", "decoy": 9102, "reason": "dead_idle", "ok": true, "old_pid": 4192, "new_pid": 4218}
{"event": "release", "decoy": 9101, "reason": "check", "ok": true, "old_pid": 4210, "new_pid": 4227}
{"event": "fork_ok", "session": "idle-cap-1", "decoy": 9102}
{"event": "route", "session": "idle-cap-1", "to": "target", "status": 200}
{"event": "route", "session": "idle-cap-1", "to": "decoy", "status": 200, "replay": true}
{"event": "fork_ok", "session": "idle-cap-2", "decoy": 9101}
{"event": "route", "session": "idle-cap-2", "to": "target", "status": 200}
{"event": "route", "session": "idle-cap-2", "to": "decoy", "status": 200, "replay": true}
{"event": "route", "session": "user-normal", "to": "target", "status": 200}
```
