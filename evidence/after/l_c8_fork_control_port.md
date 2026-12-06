# l. C8: 외부에서 공개 포트로 /__hp/fork 를 보내 세션 고정, 미끼 상태 주입, 풀 고갈 (수정 후)

- 기준: main `7f73bf7` 위에 이 PR 의 `proxy/proxy.py` 수정과 PR #31 의 `honeypatch/config.py` 한 줄(`CONTROL_PORT = 8081`)을 얹은 상태
- 실행 환경: Windows 11 Pro 10.0.26200 (네이티브), Python 3.13.14
- 이슈: #22. `proxy.py` 김영석(이 PR), `hp.py` 전민기(PR #29 에서 반영), `config.py` 이현우(PR #31)
- 수정 전 기록: [`../before/i_c8_fork_external.md`](../before/i_c8_fork_external.md) (Linux, `5d136e4`)
- 수집 스크립트: [`fork_control_port.py`](fork_control_port.py), 응답 시간은 [`fork_timing.py`](../../experiments/fork_timing.py)

## 고친 방식

프록시가 공개 포트(8080) 말고 `127.0.0.1` 의 제어 포트(`CONTROL_PORT`, 8081)를 하나 더 열고, `/__hp/fork` 는 제어 포트에서만 받는다. 공개 포트로 온 `/__hp/fork` 는 다른 `/__` 경로와 똑같이 막혀 없는 경로와 같은 404 `not found` 를 받는다. 제어 포트는 `/__hp/fork` 말고는 아무것도 받지 않는다.

타깃 쪽 `hp_fork()` 는 PR #29 에서 이미 `getattr(config, "CONTROL_PORT", config.PROXY_PORT)` 로 바뀌어 있다. 프록시도 같은 식으로 값을 읽는다. 그래서 `config.py` 에 값이 없으면 둘 다 공개 포트를 쓰고(수정 전과 같음), 값이 생기면 둘 다 제어 포트로 옮겨 간다.

## 입력

허니패치 모드. 1~6단계는 수정 전 기록과 같은 입력이다. 모든 요청은 공개 포트(8080) 경유이고, 요청 줄을 정규화 없이 소켓으로 보낸다.

1. 진짜 `user-normal`: `POST /heartbeat {"payload":"hello","length":5}`, `GET /files/users.csv`
2. 외부 클라이언트(`X-Session-Id: anyone`): `POST /__hp/fork {"session":"user-normal","state":{"sessions":[]}}`. 비교용으로 같은 본문의 `POST /nope`
3. 진짜 `user-normal`: 1과 같은 요청 두 개
4. 외부 클라이언트: `POST /__hp/fork {"session":"attacker-9","state":{"sessions":[{"sid":"zz","token":"INJECTED_BY_FORK","user":"evil","ip":"6.6.6.6"}]}}`
5. `attacker-9`: `POST /heartbeat {"payload":"hi","length":64}`
6. 진짜 공격 `attacker-1`: `POST /heartbeat {"payload":"hi","length":64}`
7. 제어 포트로 `GET /__health`, `POST /heartbeat`
8. 제어 포트를 LISTEN 중인 주소 (Windows `netstat -ano -p TCP`, macOS `netstat -an -p tcp`, Linux `ss -ltn`)

판정 항목은 9개다. 2단계에서 셋(404 인가, fork_ok 가 없는가, `POST /nope` 와 status, 헤더, 본문까지 같은가), 3~6단계에서 하나씩, 7, 8단계에서 하나씩. 헤더는 요청마다 달라지는 `Date` 만 빼고 비교한다. `config.CONTROL_PORT` 가 없으면 7, 8단계 항목은 어김으로 센다.

## 실행 명령

```bash
# 포트 8080, 8081, 9000, 9101, 9102 가 비어 있어야 한다
python3 evidence/after/fork_control_port.py
python3 experiments/fork_timing.py
```

## 출력

### 수정 전 (main 그대로, 9건 중 9건 어김, exit=1)

Windows 에서 다시 받았다. Linux 에서 받은 수정 전 기록과 status, 본문, 로그가 같다. `users.csv` 길이만 99 바이트에서 102 바이트로 다른데, Windows 체크아웃의 줄 끝(CRLF) 때문이다.

| 단계 | 요청 | status | 본문(앞부분) | defender.jsonl |
|---|---|---|---|---|
| 1 | user-normal hello/5 | 200 | `hello` | route target |
| 1 | user-normal `/files/users.csv` | 200 | `s-alice,alice,9f2c4e81a7b3d065,...` (진짜 비밀 6건) | route target |
| 2 | **외부** `POST /__hp/fork` (session user-normal) | **200** | `forked` | **`fork_ok session=user-normal decoy=9101`** |
| 3 | user-normal hello/5 | 200 | `hello` | route **decoy** |
| 3 | user-normal `/files/users.csv` | 200 | **`s-marta,marta,19cdb835c44c1b84,...`** (가짜) | route decoy |
| 4 | **외부** `POST /__hp/fork` (상태 주입) | **200** | `forked` | `fork_ok session=attacker-9 decoy=9102` |
| 5 | attacker-9 hi/64 | 200 | **`hiINJECTED_BY_FORK\|evil\|6.6.6.6;...`** | route decoy |
| 6 | 진짜 공격 attacker-1 hi/64 | **400** | `bad heartbeat` | **`fork_fail reason="decoy pool empty"`**, route target 400 |

### 수정 후 (이 PR + PR #31, 9건 중 0건 어김, exit=0)

| 단계 | 요청 | status | 본문(앞부분) | defender.jsonl |
|---|---|---|---|---|
| 1 | user-normal hello/5 | 200 | `hello` | route target |
| 1 | user-normal `/files/users.csv` | 200 | `s-alice,...` (진짜 비밀 6건) | route target |
| 2 | **외부** `POST /__hp/fork` (session user-normal) | **404** | `not found` | **`blocked path=/__hp/fork`** |
| 2 | 비교: `POST /nope` | 404 | `not found` | route target 404 |
| 3 | user-normal hello/5 | 200 | `hello` | route **target** |
| 3 | user-normal `/files/users.csv` | 200 | **`s-alice,...`** (진짜) | route target |
| 4 | **외부** `POST /__hp/fork` (상태 주입) | **404** | `not found` | `blocked path=/__hp/fork` |
| 5 | attacker-9 hi/64 | 200 | 64바이트 가짜 힙, `INJECTED` 없음 | `fork_ok decoy=9101`, route target, route decoy (replay) |
| 6 | 진짜 공격 attacker-1 hi/64 | **200** | 64바이트 가짜 힙 | **`fork_ok decoy=9102`**, route target, route decoy (replay) |
| 7 | 제어 포트 `GET /__health` | 404 | `not found` | `control_reject` |
| 7 | 제어 포트 `POST /heartbeat` | 404 | `not found` | `control_reject` |
| 8 | 8081 을 LISTEN 중인 주소 | | `['127.0.0.1']` | |

2단계 헤더 비교 (`Date` 제외):

```
막힌 fork 헤더: [('Server', 'BaseHTTP/0.6 Python/3.13.14'), ('Content-Type', 'application/octet-stream'), ('Content-Length', '9')]
/nope 헤더    : [('Server', 'BaseHTTP/0.6 Python/3.13.14'), ('Content-Type', 'application/octet-stream'), ('Content-Length', '9')]
```

수정 전에는 막히지 않고 `forked` 가 나갔으므로 `Content-Type` 이 없고 `Content-Length` 가 6 이었다.

## 합치는 순서 (PR #31 과의 관계)

`proxy.py` 와 `config.py` 를 조합해 네 가지 상태로 돌렸다.

| 상태 | `proxy.py` | `config.py` | 이 스크립트 | `run_demo` | `run_extra` |
|---|---|---|---|---|---|
| A. main 그대로 | main | main | 9건 중 9건 어김 | 15/15 | 15/17 |
| B. 이 PR 만 | 이 PR | main | 9건 중 9건 어김 | 15/15 | 15/17 |
| C. 이 PR 과 PR #31 | 이 PR | PR #31 | **9건 중 0건 어김** | 15/15 | **16/17** |
| D. PR #31 만 | main | PR #31 | 9건 중 9건 어김 | **9/15** | 돌리지 않음 |

- B: 이 PR 만 먼저 들어가면 main 과 똑같이 동작한다. C8 은 그대로 열려 있지만 깨지는 것은 없다.
- D: PR #31 만 먼저 들어가면 타깃이 열려 있지 않은 8081 로 fork 를 보내 허니패치가 전부 깨진다(`run_demo` 9/15, 허니패치 fork 항목 6건 FAIL). 이때 6단계 응답이 2078ms 로 늘어나는데, Windows 가 거부된 연결을 2초 가까이 다시 시도하기 때문이다.
- 그래서 이 PR 이 PR #31 보다 먼저 들어가거나 같이 들어가야 한다.

## 응답 시간

fork 를 공개 포트로 받을 때(A)와 제어 포트로 받을 때(C) 공격 응답 시간이 같은지 `fork_timing.py` 로 쟀다. 한 번 띄울 때 서로 다른 세션으로 공격 2건을 보내고 끄기를 5번 되풀이해 10건을 얻고, 이것을 상태마다 두 번 했다.

| 상태 | 공격(fork 포함) 중앙값 | 공격 범위 | 정상 hello/5 중앙값 |
|---|---|---|---|
| A (수정 전) 1회 | 46ms | 31~89ms | 16ms |
| C (수정 후) 1회 | 52ms | 17~77ms | 5ms |
| A (수정 전) 2회 | 59ms | 20~94ms | 9ms |
| C (수정 후) 2회 | 54ms | 20~78ms | 25ms |

범위가 겹치고 중앙값 차이도 회차 사이 차이보다 작아서, 제어 포트로 옮겼다고 fork 가 느려지지는 않았다. 공격 응답이 정상 응답보다 수십 ms 느린 것은 fork(미끼 acquire, restore, 재전송) 자체의 비용이고 수정 전과 같다. 이 차이는 14주차 응답 시간 실험에서 다룰 대상이다.

## 회귀 (C 상태)

- `python demo/run_demo.py`: **15/15 통과**
- `python demo/run_extra.py`: **16/17 통과** (17건 중 1건 어김). 남은 것은 `C5`(이현우, 명세상 미지원으로 분류)다. `C8` 이 FAIL 에서 PASS 로 바뀌었다.
- `check_files` 5/5, `check_release` 6/6, `check_timeout` 6/6, `check_orphan` PASS
- 모두 끝난 뒤 남은 미끼 프로세스 0개, 8080, 8081, 9000, 9101, 9102 점유 없음
- 고정 사례(`demo/fixed_cases.json`), 추가 사례와 그 기대값, 판정 코드는 바꾸지 않았다.

## 관찰

1. **원인은 프록시가 fork 요청을 보낸 쪽을 구분할 장치가 없었던 것이다.** 수정 전 기록의 관찰 1과 같다. 타깃의 fork 요청과 외부 클라이언트의 요청이 같은 공개 포트, 같은 형식이었다.

2. **원논문 대응.** 원논문 3절 CR-Service 문단(4쪽)에서 CR-Controller 와 CR-Service 는 유닉스 도메인 소켓으로 이야기하고(fork 요청이 타깃에서 프록시의 CR-Controller 로 가는 순서는 같은 절 Reverse Proxy 문단의 Step 3~4), 그 경로는 외부 요청이 지나는 길과 나뉘어 있다. 축소 구현에서는 팀이 정한 대로 `127.0.0.1` 의 TCP 포트(8081, PR #31)로 나눴다.

3. **이 분리는 위협 모델 전제 위에서만 뜻이 있다.** 8081 은 `127.0.0.1` 에만 열리지만, 이 구현은 타깃(9000)과 미끼(9101, 9102)도 모두 `127.0.0.1` 에 있다. 공격자가 공개 포트 말고 다른 포트에 직접 닿는 경우를 막지 못하는 것은 반례 C10(Issue #24)과 같은 처지다.

4. **막힌 fork 는 없는 경로와 헤더까지 같다.** 지민이 PR #27 리뷰에서 "C9 스크립트는 헤더를 비교하지 않는다"고 짚었는데, 이 스크립트는 2단계에서 헤더까지 비교한다.

5. **방어자 로그에서 외부 fork 시도가 구분된다.** 수정 전 관찰 5에서는 외부 fork 도 정상 fork 와 똑같은 `fork_ok` 로 남아 순서로만 구분할 수 있었다. 이제 공개 포트로 온 시도는 `blocked path=/__hp/fork`, 제어 포트에 온 fork 아닌 요청은 `control_reject` 로 남고, `fork_ok` 는 타깃이 보낸 fork 에만 남는다.

6. **`attacker.jsonl` 에는 여전히 남지 않는다.** 공개 포트의 `/__` 경로는 PR #20 이후 `attacker.jsonl` 기록 대상에서 빠져 있어, 외부 fork 시도도 `defender.jsonl` 의 `blocked` 에만 남는다. 공격자 행위 기록에 넣을지는 이 PR 에서 정하지 않았다.

7. **C3, C5, C6 와의 관계.** 수정 전 기록은 C8 이 상태 주입(C3), 세션 고정(C5), 풀 고갈(C6)을 공격 입력 없이 일으킨다고 적었다. 이제 공개 포트로는 그 셋을 일으킬 수 없다(2~6단계). 다만 C5 자체(세션 ID 를 사칭한 뒤 위반 입력을 보내는 것)는 그대로이고, C6 도 진짜 공격 2건이면 여전히 고갈된다. 이 PR 이 없앤 것은 "공격 입력 없이" 쪽이다.

8. **`request_target_parity.py` 의 `internal()`.** 지민이 PR #27 리뷰에서 "`internal()` 은 `/__hp/fork` 를 내부 경로로 보는데 프록시는 `_fork()` 로 넘긴다"고 짚었다. PR #31 까지 들어가면 프록시도 공개 포트의 `/__hp/fork` 를 막으므로 둘이 맞게 된다. 그 스크립트는 고치지 않았다.

9. **404 를 한 곳에서 만든다.** 공개 포트의 차단, 중계 실패, 제어 포트의 거부가 모두 같은 404 를 내야 해서 `_not_found()` 하나로 모았다. 전에는 같은 줄이 두 곳에 따로 적혀 있었다.
