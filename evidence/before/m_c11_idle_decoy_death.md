# m. C11 남은 부분: 풀에서 놀고 있던 미끼가 죽으면 풀이 감지하지 못함 (Issue #28)

- 기준 커밋: `116d24d` (main, 소스 수정 없이 실행) · 실행 환경: Ubuntu (WSL2), Python 3.12.3
- 확인 스크립트: [`tests/decoy_pool/check_idle_death.py`](../../tests/decoy_pool/check_idle_death.py) (수정 후에도 같은 스크립트로 비교)
- 관련: C11 프록시 쪽(고정된 미끼가 죽은 경우)은 PR #35에서 고쳤다(`evidence/after/k_c11_decoy_death.md`). 이 문서는 **아직 어떤 세션에도 배정되지 않은 미끼**가 죽은 경우다.

## 입력
허니패치 모드, 미끼 풀 2개(9101, 9102), 제어 포트 8081. 모든 요청은 공개 포트(8080) 경유 `POST /heartbeat`.

| 단계 | 내용 |
|---|---|
| 1 | 기준 공격 `idle-base` `{"payload":"hi","length":64}` (응답 시간 기준값), 그 미끼는 release로 되돌림 → 풀 `[9102, 9101]` |
| 2 | 다음에 배정될 미끼 9102를 죽인다. 풀에는 알리지 않는다 |
| 3 | 곧바로 공격 `idle-attacker-1` hi/64 |
| 4 | 5초 기다린 뒤 9102가 다시 떴는지, 풀 목록 |
| 5 | 공격 1의 미끼(있으면)를 되돌린 뒤 새 공격자 2명(`idle-cap-1`, `idle-cap-2`) hi/64 → 풀 크기 2를 다 쓸 수 있는지 |
| 6 | 정상 사용자 `user-normal` `{"payload":"hello","length":5}` |

미끼를 죽이는 방법은 두 가지로 돌렸고 결과가 같았다.
- **A. Linux, PID 지정 SIGKILL:** `/proc`에서 9102의 `server/app.py` PID를 찾아 `SIGKILL`. launcher는 `watch_child`가 미끼 종료를 보고 곧바로 끝난다(종료 코드 0).
- **B. 운영체제 명령 없이:** launcher의 stdin 파이프를 닫는다(풀 내부 핸들 사용). launcher가 미끼를 끄고 끝난다. `check_idle_death.py`의 기본 방식이며 Windows·macOS에서도 같은 코드로 돈다.

## 실행 명령
```bash
python3 tests/decoy_pool/check_idle_death.py     # 방법 B. 타깃은 스크립트가 띄우고, 프록시·풀은 스크립트 안에서 띄움
# 방법 A는 같은 스크립트의 kill_idle_decoy()만 Linux PID SIGKILL로 바꾼 임시 래퍼로 돌렸다(커밋하지 않음)
```

## 출력 (방법 A, B 같음. 아래는 A)

| 단계 | 결과 |
|---|---|
| 1 기준 공격 | 200, 64B, 24ms, `fork_ok decoy=9101` |
| 2 미끼 9102 종료 | app.py PID 2281 SIGKILL → launcher(pid 2276) 종료 코드 0, 9102 비어 있음. **풀이 보는 목록은 그대로 `[9102, 9101]`** |
| 3 공격 1 | **400 `bad heartbeat`**, 13B, 13ms, 진짜 비밀 0. **`fork_ok`도 `fork_fail`도 없음** |
| 4 5초 뒤 | 풀 `[9101]`, 9102 launcher pid 그대로(2276, 죽은 프로세스), `/__health` 응답 없음 → **9102는 돌아오지 않음** |
| 5 풀 크기 확인 | 1번째 200·`fork_ok decoy=9101`, **2번째 400·`fork_fail decoy pool empty`** → 풀이 사실상 1개 |
| 6 정상 사용자 | 200 `hello` |

`check_idle_death.py` 판정: **2/5 통과**, 종료 코드 1.

| 확인 항목 | 기대(수정 후) | 실제(수정 전) | 판정 |
|---|---|---|---|
| 미끼가 죽은 직후의 공격도 살아 있는 미끼로 (200, fork_ok, 비밀 0) | 200·fork_ok(9101) | 400, fork 로그 없음 | FAIL |
| 응답 시간이 기준 + 300ms 안 | 기준(24ms) 근처 | 13ms | PASS |
| 죽은 포트가 5초 안에 새 프로세스로 풀에 돌아옴 | 9102 새 pid, `/__health` 200 | 돌아오지 않음 | FAIL |
| 새 공격자 2명(풀 크기)이 모두 미끼를 받음 | 2명 모두 fork_ok | 1명만, 2번째는 fork_fail | FAIL |
| 정상 사용자는 영향 없음 | 200 hello | 200 hello | PASS |

## 관찰
1. **풀은 미끼가 죽었는지 보지 않는다.** `pool.acquire()`는 `AVAILABLE` 목록 맨 앞을 그대로 꺼낸다(`proxy/pool.py` 96~99행). launcher는 미끼가 죽으면 바로 끝나지만(`decoy_launcher.py`의 `watch_child`), 풀은 그 종료를 확인하지 않는다.
2. **죽은 포트를 받은 fork는 기록 없이 실패한다.** 프록시 `_fork()`(`proxy/proxy.py` 166행)의 `/__hp/restore` 중계가 `ConnectionRefusedError`로 예외를 내고 처리 스레드가 끝난다. 제어 포트 응답이 없으니 타깃의 `hp_fork()`는 실패로 보고 원래 패치 동작(400)을 실행한다. `fork_fail`도 남지 않아 방어자 로그로는 이유를 알 수 없다(`route ... status 400` 한 줄뿐).
   ```
   File "proxy/proxy.py", line 166, in _fork
   File "proxy/proxy.py", line 117, in forward
   ConnectionRefusedError: [Errno 111] Connection refused
   ```
3. **그 포트는 풀에서 영영 사라진다.** acquire로 꺼낸 뒤 고정(`PINNED`)도 release도 되지 않으므로 `reap_idle()`의 타임아웃 회수 대상도 아니다. 풀 크기가 2 → 1로 줄고, 이후 공격자 2명 중 1명은 `decoy pool empty`로 400을 받는다(C6 고갈이 더 빨리 온다).
4. **공격자 쪽에서 보면** 원래 미끼로 갔어야 할 공격이 패치된 서버의 응답(400)을 받는다. 다음 공격자는 200(미끼)을 받으므로, 같은 공격에 응답이 갈리는 것이 드러난다.
5. 응답 시간은 기준보다 짧았다(13ms 대 24ms). 수정할 때 이 경로에 미끼 기동(약 0.6초)을 넣으면 원논문 §7이 꼽는 응답 시간 탐지 경로가 생기므로, 수정 후에도 이 시간이 기준 근처여야 한다.
6. 고정 사례 3종에는 미끼 종료가 없어 `run_demo.py`는 15/15, `run_extra.py`는 16/17(남은 FAIL C5)로 그대로다.

## 로그 발췌 (방법 A, 시각 `t` 제외)

defender.jsonl:
```json
{"event": "fork_ok", "session": "idle-base", "decoy": 9101}
{"event": "route", "session": "idle-base", "to": "target", "status": 200}
{"event": "route", "session": "idle-base", "to": "decoy", "status": 200, "replay": true}
{"event": "release", "decoy": 9101, "reason": "check", "ok": true, "old_pid": 2275, "new_pid": 2292}
{"event": "route", "session": "idle-attacker-1", "to": "target", "status": 400}
{"event": "fork_ok", "session": "idle-cap-1", "decoy": 9101}
{"event": "route", "session": "idle-cap-1", "to": "target", "status": 200}
{"event": "route", "session": "idle-cap-1", "to": "decoy", "status": 200, "replay": true}
{"event": "fork_fail", "session": "idle-cap-2", "reason": "decoy pool empty"}
{"event": "route", "session": "idle-cap-2", "to": "target", "status": 400}
{"event": "route", "session": "user-normal", "to": "target", "status": 200}
```
(`idle-attacker-1`의 fork 시도는 로그에 없다. 9102가 죽은 뒤 다시 뜬 기록도 없다.)
